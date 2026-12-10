"""SE-01 conditional engineering bounds and explicit missing guarantees, 15 to 35 C."""
import json


def calculate():
    # Worst absolute excursions from the INA301 table's 25 C / 12 V CM / 5 V supply.
    # 15–35 C service range. Offset/drift, common mode, supply and comparator terms add.
    gain_lo = 100 * (1 - .002) * (1 - 10 * 10e-6)
    gain_hi = 100 * (1 + .002) * (1 + 10 * 10e-6)
    input_error = 35e-6 + 10 * 0.5e-6 + 9.0 / 10**(110/20) + 2.3 * 10e-6
    # Comparator's output-referred offset + allowance for the listed full-scale nonlinearity.
    comp_error = 4.5e-3 + 5 * 0.0001
    rlo = 0.27 * .99 * (1 - 10 * 250e-6)
    rhi = 0.27 * 1.01 * (1 + 10 * 250e-6)
    vl = 79.2e-6 * 9310 * .999 * (1 - 10 * 25e-6)
    vh = 80.8e-6 * 9310 * 1.001 * (1 + 10 * 25e-6)
    lo = ((vl-comp_error)/gain_hi-input_error)/rhi
    hi = ((vh+comp_error)/gain_lo+input_error)/rlo
    normal = 0.02156461714285714  # prior power_bounds.py, includes earlier ring auxiliary branches
    # Conditional component maxima; ADG figure comes from the lower-voltage table.
    # DCR at operating temperature and routed copper are separate, measurable allocations.
    path_25 = rhi + 1.335 + 0.65/2
    # This is an engineering corner, requiring measurement of all three missing limits.
    overdrive_A = 0.001 / rlo
    slope = 5 / 850e-6
    return {
        "conditional_pickup_mA": [1000*lo, 1000*hi],
        "normal_allocation_mA": normal*1000,
        "margin_from_allocated_normal_to_lower_pickup_mA": (lo-normal)*1000,
        "max_required_for_1mV_overdrive_mA": (hi+overdrive_A)*1000,
        "max_pack_mA_if_1us_from_1mV_overdrive_and_1mA_other": (hi+overdrive_A+slope*1e-6+.001)*1000,
        "available_ns_from_1mV_overdrive_to_open_under_slew_assumptions":
            (0.040-0.001-hi-overdrive_A)/slope*1e9,
        "listed_25C_component_drop_mV_before_copper_at_normal": path_25*normal*1000,
        "total_path_ohms_allowed_at_allocated_normal": .045/normal,
        "source_bias_cap_initial_mA_if_port_off_and_R1_min": 4.2/(150*.99)*1000,
        "fast_event_guard_J_at_40mA_4p2V_60us": .040*4.2*60e-6,
        "guaranteed_all_corner_pickup_mA": None,
        "guaranteed_fault_to_isolation_us_in_application": None,
        "guaranteed_application_peak_mA": None,
        "guaranteed_complete_normal_path_drop_mV": None,
    }


if __name__ == "__main__":
    print(json.dumps(calculate(), indent=2, allow_nan=False))
