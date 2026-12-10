"""Pack terminal fault energy. Conditional calculations only, never a bench result."""
import json

from power_bounds import calculate


def fault_bounds():
    board = calculate()
    vmax = 4.2
    imax = board["pack_mA_under_settled_current_limiting"] / 1000
    rmin = board["sense_R_ohm"][0]
    # Current and voltage corners from the LTC4210 table. Actual C8 must be measured.
    c8_high = 100e-9 * 1.10 * 1.15
    timer_s = c8_high * 1.38 / 25e-6

    # Design requirements, not part specifications. Includes comparator overdrive,
    # actuator delay, tolerances, source-side housekeeping and capacitive feedthrough.
    detect_A, max_off_s, min_L_H = 0.030, 1e-6, 680e-6
    max_inductor_V, max_other_A = 5.0, 0.001
    new_peak_A = detect_A + max_inductor_V * max_off_s / min_L_H + max_other_A
    branch_A = 0.018 + board["auxiliary_mA_table_budget"] / 1000
    vleft = board["min_U1_VIN_at_cell_3V_if_allocations_hold_V"] - 0.045

    return {
        "basis": "Analytical or proposed. No physical or simulation results.",
        "pcm_overcurrent_detection_A": [1.8, 2.8],
        "pcm_overcurrent_detection_ms": [4.5, 12],
        "conditional_detection_energy_mJ_per_A_of_independently_bounded_current":
            vmax * 0.012 * 1000,
        "illustrative_2p8A_constant_for_12ms_mJ": vmax * 2.8 * 0.012 * 1000,
        "short_row_as_printed_us": [3200, 600],
        "illustrative_3p2ms_mJ_per_A": vmax * 0.0032 * 1000,
        "overload_after_loop_settles_conditional_pack_mA": imax * 1000,
        "continuous_fault_timer_corner_ms": timer_s * 1000,
        "energy_during_settled_timer_interval_mJ": vmax * imax * timer_s * 1000,
        "additional_unsettled_energy_mJ_per_A_per_ms": vmax,
        "shunted_resistive_fault_ceiling_A_excluding_aux_at_3V": 3.0 / rmin,
        "shunted_resistive_fault_ceiling_A_excluding_aux_at_4p2V": vmax / rmin,
        "upstream_60ohm_at_pack_terminals_mA_at_3V_and_4p2V": [3/60*1000, vmax/60*1000],
        "upstream_60ohm_J_per_second_at_3V_and_4p2V": [3**2/60, vmax**2/60],
        "pack_pcm_dc_loss_allocation_mV_at_40mA_using_80mohm": 0.040 * 0.080 * 1000,
        "fault_energy_upper_bound_J_from_published_pack_and_board_data": {
            "hot_short_until_limiting_and_open": None,
            "lead_or_J1_short_until_PCM_open": None,
            "bypass_below_guaranteed_trip_until_isolation": None,
            "shorted_Q1_until_isolation": None,
            "internal_cell_heat": None,
        },
        "source_end_design_targets": {
            "latest_detection_A": detect_A, "max_to_isolation_s": max_off_s,
            "minimum_incremental_inductance_H": min_L_H, "max_inductor_voltage_V": max_inductor_V,
            "all_other_source_current_A": max_other_A, "conditional_peak_mA": new_peak_A * 1000,
            "coupon_L_winding_loss_at_board_current_mV_25C": 1.335 * branch_A * 1000,
            "max_new_path_drop_V": 0.045, "normal_total_board_A": branch_A,
            "U1_VIN_with_extra_allocated_drop_at_cell_3V": vleft,
            "extra_stage_post_detection_energy_uJ_if_targets_hold": vmax * new_peak_A * max_off_s * 1e6,
        },
    }


if __name__ == "__main__":
    print(json.dumps(fault_bounds(), indent=2, sort_keys=True, allow_nan=False))
