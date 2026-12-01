import logging
from typing import List, Optional, Dict, Tuple, Any
from .async_modbusclient import AsyncModbusClient
from .modbusclient import (
    create_request,
    create_write_request,
    create_write_multiple_request,
    decode_modbus_response,
    decode_write_response,
)
from .isolar import BatteryData, PVData, GridData, OutputData, SystemStatus, OperatingMode
import datetime
from .models import (
    MODEL_CONFIGS,
    ModelConfig,
    OUTPUT_SOURCE_PRIORITY_MAP,
    CHARGER_SOURCE_PRIORITY_MAP,
)

# Set up logging
logger = logging.getLogger(__name__)

class AsyncISolar:
    def __init__(self, inverter_ip: str, local_ip: str, model: str = "ISOLAR_SMG_II_11K"):
        self.client = AsyncModbusClient(inverter_ip=inverter_ip, local_ip=local_ip)
        self._transaction_id = 0x0772
        
        if model not in MODEL_CONFIGS:
            raise ValueError(f"Unknown inverter model: {model}. Available models: {list(MODEL_CONFIGS.keys())}")
        
        self.model = model
        self.model_config = MODEL_CONFIGS[model]
        logger.warning(f"AsyncISolar initialized with model: {model}")

    def update_model(self, model: str):
        """Update the model configuration."""
        if model not in MODEL_CONFIGS:
            raise ValueError(f"Unknown inverter model: {model}. Available models: {list(MODEL_CONFIGS.keys())}")
        
        logger.warning(f"Updating AsyncISolar to model: {model}")
        self.model = model
        self.model_config = MODEL_CONFIGS[model]

    def _get_next_transaction_id(self) -> int:
        """Get next transaction ID and increment counter."""
        current_id = self._transaction_id
        self._transaction_id = (self._transaction_id + 1) & 0xFFFF  # Wrap around at 0xFFFF
        return current_id

    async def _read_registers_bulk(self, register_groups: list[tuple[int, int]], data_format: str = "Int") -> list[Optional[list[int]]]:
        """Read multiple groups of registers in a single connection."""
        try:
            # Create requests for each register group
            requests = [
                create_request(self._get_next_transaction_id(), 0x0001, 0x00, 0x03, start, count)
                for start, count in register_groups
            ]
            
            logger.debug(f"Sending bulk request for register groups: {register_groups}")
            responses = await self.client.send_bulk(requests)
             
            # Initialize results array with None values
            decoded_groups = [None] * len(register_groups)
            
            # Process each response individually
            for i, (response, (_, count)) in enumerate(zip(responses, register_groups)):
                try:
                    if response:  # Only decode if we got a response
                        decoded = decode_modbus_response(response, count, data_format)
                        logger.debug(f"Decoded values for group {i}: {decoded}")
                        decoded_groups[i] = decoded
                    else:
                        logger.warning(f"No response for register group {register_groups[i]}")
                except Exception as e:
                    logger.warning(f"Failed to decode register group {register_groups[i]}: {e}")
                    # Keep None for this group
                
            return decoded_groups
            
        except Exception as e:
            logger.error(f"Error reading register groups: {str(e)}")
            return [None] * len(register_groups)

    async def _read_values(self, category: Optional[str] = None) -> Optional[Dict[str, Any]]:
        """Read and decode register values for the given category (or all if None)."""
        register_groups = self._create_register_groups(category=category)
        if not register_groups:
            return {}

        results = await self._read_registers_bulk(register_groups)
        if not results or all(r is None for r in results):
            return None

        values: Dict[str, Any] = {}
        for i, (start_address, count) in enumerate(register_groups):
            if results[i] is None:
                continue

            for reg_name, config in self.model_config.register_map.items():
                if category is not None and config.category != category:
                    continue
                if start_address <= config.address < start_address + count:
                    idx = config.address - start_address
                    if idx < len(results[i]):
                        values[reg_name] = self.model_config.process_value(reg_name, results[i][idx])
        return values

    def _build_data_tuple(
        self, values: Optional[Dict[str, Any]]
    ) -> tuple[Optional[BatteryData], Optional[PVData], Optional[GridData], Optional[OutputData], Optional[SystemStatus]]:
        if not values:
            return None, None, None, None, None
        return (
            self._create_battery_data(values),
            self._create_pv_data(values),
            self._create_grid_data(values),
            self._create_output_data(values),
            self._create_system_status(values),
        )

    async def get_telemetry_data(
        self,
    ) -> tuple[Optional[BatteryData], Optional[PVData], Optional[GridData], Optional[OutputData], Optional[SystemStatus]]:
        """Get fast-changing telemetry data without reading slow configuration registers."""
        logger.debug(f"Getting telemetry data for model: {self.model}")
        values = await self._read_values(category="telemetry")
        return self._build_data_tuple(values)

    async def get_config_data(self) -> Optional[Dict[str, Any]]:
        """Get configuration and static metadata registers."""
        logger.debug(f"Getting configuration data for model: {self.model}")
        values = await self._read_values(category="config")
        if values is None:
            return None
        if not values:
            return {}
        out_prio = values.get("output_source_priority")
        chg_prio = values.get("charger_source_priority")
        if out_prio is not None:
            values["output_source_priority_name"] = OUTPUT_SOURCE_PRIORITY_MAP.get(out_prio, str(out_prio))
        if chg_prio is not None:
            values["charger_source_priority_name"] = CHARGER_SOURCE_PRIORITY_MAP.get(chg_prio, str(chg_prio))
        serial = self._decode_serial_number(values)
        if serial is not None:
            values["serial_number"] = serial
        return values

    async def get_all_data(self) -> tuple[Optional[BatteryData], Optional[PVData], Optional[GridData], Optional[OutputData], Optional[SystemStatus]]:
        """Get all inverter data in a single bulk request."""
        logger.debug(f"Getting all data for model: {self.model}")
        values = await self._read_values(category=None)
        return self._build_data_tuple(values)

    async def write_register(self, register_name: str, value: int) -> bool:
        """Write a raw integer value to a single holding register."""
        address = self.model_config.get_address(register_name)
        if address is None or address == 0:
            logger.error(f"Register {register_name} not found or not writable for model {self.model}")
            return False

        transaction_id = self._get_next_transaction_id()
        write_fc = self.model_config.write_function_code
        if write_fc == 0x10:
            request = create_write_multiple_request(transaction_id, 0x0001, 0x00, address, [value])
        else:
            request = create_write_request(transaction_id, 0x0001, 0x00, write_fc, address, value)

        logger.info(f"Writing value {value} to register {register_name} (address {address}, fc=0x{write_fc:02x})")
        responses = await self.client.send_bulk([request])

        if responses and len(responses) > 0:
            logger.debug(f"Write response: {responses[0]}")
            ok, detail = decode_write_response(responses[0], write_fc)
            if not ok:
                logger.error(f"Write failed for {register_name} (address {address}): {detail}")
            return ok

        return False

    async def close(self) -> None:
        """Close any active Modbus server/socket connection."""
        await self.client._cleanup_server()

    async def probe_register_ranges(self, ranges: list[tuple[int, int]]) -> Dict[int, Optional[int]]:
        """Read arbitrary register ranges with single-register fallback on failures."""
        results: Dict[int, Optional[int]] = {}
        group_vals = await self._read_registers_bulk(ranges, data_format="Int")
        for (start, count), vals in zip(ranges, group_vals):
            if vals is not None:
                for i, v in enumerate(vals):
                    results[start + i] = v
            else:
                singles = await self._read_registers_bulk(
                    [(r, 1) for r in range(start, start + count)],
                    data_format="Int",
                )
                for r, sval in zip(range(start, start + count), singles):
                    results[r] = sval[0] if sval is not None else None
        return results

    async def test_same_value_write(self, address: int) -> Dict[str, Any]:
        """Read a register and write back the exact same value using FC 0x06 and 0x10."""
        vals = await self._read_registers_bulk([(address, 1)], data_format="Int")
        if not vals or not vals[0]:
            return {"register": address, "error": "read_failed"}
        cur_val = vals[0][0] & 0xFFFF
        req_06 = create_write_request(self._get_next_transaction_id(), 0x0001, 0x00, 0x06, address, cur_val)
        req_10 = create_write_multiple_request(self._get_next_transaction_id(), 0x0001, 0x00, address, [cur_val])
        resp_06 = await self.client.send_bulk([req_06], retry_count=1)
        resp_10 = await self.client.send_bulk([req_10], retry_count=1)
        ok_06, msg_06 = decode_write_response(resp_06[0] if resp_06 else "", 0x06)
        ok_10, msg_10 = decode_write_response(resp_10[0] if resp_10 else "", 0x10)
        return {
            "register": address,
            "current_value": cur_val,
            "fc_0x06_ok": ok_06,
            "fc_0x06_detail": msg_06,
            "fc_0x10_ok": ok_10,
            "fc_0x10_detail": msg_10,
        }

        
    def _create_register_groups(self, category: Optional[str] = None) -> list[tuple[int, int]]:
        """Create optimized register groups for reading."""
        # Get all valid register addresses for the requested category
        addresses = [
            config.address
            for config in self.model_config.register_map.values()
            if config.address > 0 and (category is None or config.category == category)
        ]
        
        if not addresses:
            return []
            
        # Sort addresses
        addresses.sort()
        
        # Group consecutive registers
        groups = []
        current_start = addresses[0]
        current_end = current_start
        
        for addr in addresses[1:]:
            # If address is consecutive or close enough, extend the current group
            if addr <= current_end + 10:  # Allow small gaps to reduce number of requests
                current_end = addr
            else:
                # Add the current group and start a new one
                groups.append((current_start, current_end - current_start + 1))
                current_start = addr
                current_end = addr
                
        # Add the last group
        groups.append((current_start, current_end - current_start + 1))
        
        return groups
        
    def _create_battery_data(self, values: Dict[str, Any]) -> Optional[BatteryData]:
        """Create BatteryData object from processed values."""
        try:
            if all(key in values for key in ["battery_voltage", "battery_current", "battery_power", "battery_soc", "battery_temperature"]):
                return BatteryData(
                    voltage=values["battery_voltage"],
                    current=values["battery_current"],
                    power=values["battery_power"],
                    soc=values["battery_soc"],
                    temperature=values["battery_temperature"],
                    ac_charging_power=values.get("ac_charging_power"),
                )
        except Exception as e:
            logger.warning(f"Failed to create BatteryData: {e}")
        return None
        
    def _create_pv_data(self, values: Dict[str, Any]) -> Optional[PVData]:
        """Create PVData object from processed values."""
        try:
            # Check if we have at least some PV data
            if any(key in values for key in ["pv_total_power", "pv1_voltage", "pv2_voltage", "pv_temperature"]):
                if "pv_energy_total_high" in values and "pv_energy_total_low" in values:
                    pv_generated_total = round(
                        ((values["pv_energy_total_high"] << 16) | values["pv_energy_total_low"]) * 0.01,
                        2,
                    )
                else:
                    pv_generated_total = values.get("pv_energy_total")
                return PVData(
                    total_power=values.get("pv_total_power"),
                    charging_power=values.get("pv_charging_power"),
                    charging_current=values.get("pv_charging_current"),
                    temperature=values.get("pv_temperature"),
                    pv1_voltage=values.get("pv1_voltage"),
                    pv1_current=values.get("pv1_current"),
                    pv1_power=values.get("pv1_power"),
                    pv2_voltage=values.get("pv2_voltage"),
                    pv2_current=values.get("pv2_current"),
                    pv2_power=values.get("pv2_power"),
                    pv_generated_today=values.get("pv_energy_today"),
                    pv_generated_total=pv_generated_total
                )
        except Exception as e:
            logger.warning(f"Failed to create PVData: {e}")
        return None
        
    def _create_grid_data(self, values: Dict[str, Any]) -> Optional[GridData]:
        """Create GridData object from processed values."""
        try:
            if any(key in values for key in ["grid_voltage", "grid_current", "grid_power", "grid_frequency"]):
                return GridData(
                    voltage=values.get("grid_voltage"),
                    power=values.get("grid_power"),
                    frequency=values.get("grid_frequency"),
                    current=values.get("grid_current"),
                )
        except Exception as e:
            logger.warning(f"Failed to create GridData: {e}")
        return None
        
    def _create_output_data(self, values: Dict[str, Any]) -> Optional[OutputData]:
        """Create OutputData object from processed values."""
        try:
            if any(key in values for key in ["output_voltage", "output_power", "output_l2_voltage", "output_l2_power", "output_total_power"]):
                return OutputData(
                    voltage=values.get("output_voltage"),
                    current=values.get("output_current"),
                    power=values.get("output_power"),
                    apparent_power=values.get("output_apparent_power"),
                    load_percentage=values.get("output_load_percentage"),
                    frequency=values.get("output_frequency"),
                    l2_voltage=values.get("output_l2_voltage"),
                    l2_current=values.get("output_l2_current"),
                    l2_power=values.get("output_l2_power"),
                    l2_apparent_power=values.get("output_l2_apparent_power"),
                    l2_load_percentage=values.get("output_l2_load_percentage"),
                    total_current=values.get("output_total_current"),
                    total_power=values.get("output_total_power"),
                    total_apparent_power=values.get("output_total_apparent_power"),
                    total_load_percentage=values.get("output_total_load_percentage"),
                )
        except Exception as e:
            logger.warning(f"Failed to create OutputData: {e}")
        return None
        
    def _decode_serial_number(self, values: Dict[str, Any]) -> Optional[str]:
        """Decode ASCII serial number from consecutive 16-bit registers."""
        raw_bytes = bytearray()
        for i in range(10):
            key = f"serial_number_{i}"
            if key not in values:
                break
            reg_val = values[key]
            for byte in ((reg_val >> 8) & 0xFF, reg_val & 0xFF):
                if byte == 0:
                    return raw_bytes.decode("ascii", errors="ignore") or None
                raw_bytes.append(byte)
        return raw_bytes.decode("ascii", errors="ignore") or None

    def _create_system_status(self, values: Dict[str, Any]) -> Optional[SystemStatus]:
        """Create SystemStatus object from processed values."""
        try:
            # Create timestamp if time registers are available
            inverter_timestamp = None
            if all(f"time_register_{i}" in values for i in range(6)):
                try:
                    year = values["time_register_0"]
                    month = values["time_register_1"]
                    day = values["time_register_2"]
                    hour = values["time_register_3"]
                    minute = values["time_register_4"]
                    second = values["time_register_5"]
                    if year > 0 and month > 0 and day > 0:
                        inverter_timestamp = datetime.datetime(year, month, day, hour, minute, second)
                except Exception as e:
                    logger.debug(f"Failed to create timestamp: {e}")

            # Create operating mode
            if "operation_mode" in values:
                mode_value = values["operation_mode"]
                try:
                    op_mode = OperatingMode(mode_value)
                    mode_name = op_mode.name
                except ValueError:
                    op_mode = OperatingMode.FAULT
                    mode_name = f"UNKNOWN ({mode_value})"

                out_prio = values.get("output_source_priority")
                chg_prio = values.get("charger_source_priority")
                config_values = {
                    k: v
                    for k, v in values.items()
                    if 600 <= (self.model_config.get_address(k) or 0) <= 695
                }
                return SystemStatus(
                    operating_mode=op_mode,
                    mode_name=mode_name,
                    inverter_time=inverter_timestamp,
                    output_source_priority=out_prio,
                    charger_source_priority=chg_prio,
                    bulk_charging_voltage=values.get("bulk_charging_voltage"),
                    floating_charging_voltage=values.get("floating_charging_voltage"),
                    max_charging_current=values.get("max_charging_current"),
                    max_mains_charging_current=values.get("max_mains_charging_current"),
                    inverter_temperature=values.get("inverter_temperature"),
                    protocol_number=values.get("protocol_number"),
                    serial_number=self._decode_serial_number(values),
                    output_source_priority_name=OUTPUT_SOURCE_PRIORITY_MAP.get(out_prio, str(out_prio)) if out_prio is not None else None,
                    charger_source_priority_name=CHARGER_SOURCE_PRIORITY_MAP.get(chg_prio, str(chg_prio)) if chg_prio is not None else None,
                    config=config_values,
                )
        except Exception as e:
            logger.warning(f"Failed to create SystemStatus: {e}")
        return None 