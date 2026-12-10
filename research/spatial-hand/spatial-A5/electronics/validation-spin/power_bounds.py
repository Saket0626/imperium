"""Reproduce conditional circuit bounds for the protected Locate spin. SI unless named."""
import json


def calculate():
    # 1% purchase tolerance plus a 1% allowance for TCR, aging and measurement.
    # Purchasing and lot measurement must qualify this allowance.
    rmin, rmax = 2.2 * 0.98, 2.2 * 1.02
    lo, hi = 44 / rmax, 56 / rmin  # LTC4210 EC table, VCC=5 V unless noted.
    # Unsensed RUN branches in mA, with worst tabulated or allocated values.
    auxiliary_terms = dict(U8_VCC=3.5, U8_ON=0.010, U8_SENSE=0.010,
                           U2_IDD=0.0012, U7_IQ=0.0003, R1=4.2 / (100 * 0.98),
                           U1_EN=0.00025, U6_ON=0.00001)
    auxiliary = sum(auxiliary_terms.values())
    # Separate measured allocations in mV at 18 mA total downstream.
    losses = dict(lead_and_connector=60, ideal_diode=10, switch=4, sense=18*rmax,
                  pass_fet=4, copper=20)
    pre_min = 2.46 / (2.2 * 1.02)
    pre_max = 2.54 / (2.2 * 0.98)
    bounded_caps = 11.3 * 1.10 * 1.15
    return {
        "evidence_type": "conditional analytical bounds; no physical waveform",
        "application_normal_downstream_ceiling_mA_including_preload": 18,
        "sense_R_ohm": [rmin, rmax], "sense_trip_mA_at_table_conditions": [lo, hi],
        "auxiliary_mA_by_branch": auxiliary_terms, "auxiliary_mA_table_budget": auxiliary,
        "pack_mA_under_settled_current_limiting": hi+auxiliary,
        "headroom_to_40_mA_excluding_transient_overshoot": 40-hi-auxiliary,
        "total_normal_drop_allocations_mV": losses,
        "min_U1_VIN_at_cell_3V_if_allocations_hold_V": 3-sum(losses.values())/1000,
        "min_U1_VIN_for_accuracy_V": 2.8, "U1_DC_guarantee_V": [2.46, 2.54],
        "preload_range_mA": [pre_min, pre_max],
        "other_load_budget_mA": 18-pre_max,
        "local_C1_min_retention_after_tolerance_and_temperature": 0.47/(0.90*0.85),
        "populated_nominal_output_uF": 11.3, "population_high_before_module_uF": bounded_caps,
        "remaining_to_TI_200uF_for_module_and_strays": 200-bounded_caps,
        "U2_falling_V": [3.08*0.98, 3.08*1.02],
        "U2_to_U6_low_margin_V_at_specified_conditions": 0.35-0.30,
        "passive_series_min_ohm_at_4V2_for_40mA": 4.2 / 0.040,
        "passive_series_loss_V_at_18mA": (4.2 / 0.040) * 0.018,
        "U2_to_U1_low_margin_V_at_specified_conditions": 0.30-0.30,
        "absolute_pack_peak_bound_mA": None,
        "exclusions": ["fault before sense resistor or a shorted pass device", "source available fault current and response time",
                       "U8 thresholds/bias away from tabulated 5 V test", "actual load, PCB impedance, RF and ESD response",
                       "arbitrary upstream shorts and input pin/parasitic charging"]
    }


if __name__ == "__main__":
    print(json.dumps(calculate(), indent=2, sort_keys=True, allow_nan=False))
