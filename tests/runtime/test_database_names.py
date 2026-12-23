from odoo_ai.runtime.database_names import MAX_NAME, DatabaseSpec, DbName, demo_flags


def database_name(version: str, modules: list[str], demo: bool, ee: bool) -> str:
    return DatabaseSpec(version, modules, demo, ee).name()


def test_database_names_are_stable_and_readable():
    a = database_name("19.0", ["stock", "sale_management"], True, False)
    b = database_name("19.0", ["sale_management", "stock", "stock"], True, False)
    assert a == b == "specs_19_0_sale_management_stock_demo"
    assert database_name("18.0", [], True, False) == "specs_18_0_base_demo"
    assert database_name("18.0", [], False, False) == "specs_18_0_base_nodemo"
    assert database_name("19.0", [], True, True) == "specs_19_0_base_ee_demo"
    many = [f"module_number_{i}" for i in range(20)]
    long = database_name("19.0", many, True, False)
    assert len(long) <= MAX_NAME
    assert long != database_name("19.0", many[:19], True, False)


def test_database_names_decode_what_they_encode():
    for version, modules, demo, ee in [
        ("19.0", ["sale"], True, False),
        ("19.0", [], False, True),
        ("saas-18.2", ["stock"], True, True),
        ("17.0", ["x_ee_y"], False, False),
    ]:
        decoded = DbName.parse(database_name(version, modules, demo, ee))
        assert (decoded.version, decoded.demo_data, decoded.enterprise) == (version, demo, ee)


def test_hashed_and_older_names_decode_what_they_still_say():
    many = [f"x_ee_module_{i}" for i in range(20)]
    hashed = DbName.parse(database_name("saas-18.2", many, True, False))
    assert hashed.version == "saas-18.2"
    assert (hashed.demo_data, hashed.enterprise) == (None, None)
    old = DbName.parse("specs_19_0_sale")
    assert (old.version, old.demo_data, old.enterprise) == ("19.0", False, False)
    assert DbName.parse("specs_db_19_3").version == "19.0"
    assert DbName.parse("specs_db_saas_18_2_1").version == "saas-18.2"
    assert DbName.parse("specs_whatever").version == ""


def test_demo_data_flags_follow_the_odoo_version():
    assert demo_flags("19.0", True) == ["--with-demo"]
    assert demo_flags("saas-19.2", True) == ["--with-demo"]
    assert demo_flags("18.0", True) == []
    assert demo_flags("17.0", True) == []
    for version in ["17.0", "18.0", "19.0"]:
        assert demo_flags(version, False) == ["--without-demo=all"]
