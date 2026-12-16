from app.monitoring.gpu import busiest_engine


def test_busiest_engine_adds_process_contributions_and_keeps_adapters_separate():
    assert busiest_engine([
        ("pid_1_luid_a_phys_0_eng_0", 30),
        ("pid_2_luid_a_phys_0_eng_0", 40),
        ("pid_2_luid_a_phys_0_eng_1", 55),
        ("pid_2_luid_b_phys_0_eng_0", 60),
    ]) == 70
    assert busiest_engine([("pid_1_luid_a_phys_0_eng_0", 0)]) == 0
    assert busiest_engine([("pid_1_luid_a_phys_0_eng_0", 103)]) == 100
    assert busiest_engine([("total", 0)]) is None
