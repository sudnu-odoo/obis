"""Reading what Odoo's screens and code say from a small source tree, and looking it up."""

import json
from pathlib import Path

import pytest

from obis.mcp import compare
from obis.mcp.customizations import Customizations
from obis.mcp.knowledge import Index, Label, Search, in_memory, look_up
from obis.mcp.knowledge.pieces import LINES

SHOP = {
    "models/order.py": """
from odoo import fields, models

class Order(models.Model):
    _name = "shop.order"
    date_done = fields.Datetime("Date of Transfer", help="When it left.")
    company_id = fields.Many2one("shop.company")
    limit = fields.Float(related="company_id.limit")
    policy = fields.Selection([("a", "Ordered"), ("b", "Delivered")])

    def button_validate(self):
        self.date_done = fields.Datetime.now()

class Company(models.Model):
    _name = "shop.company"
    limit = fields.Float("Credit Limit")

class Settings(models.TransientModel):
    _inherit = "res.config.settings"
    shop_lock = fields.Boolean("Lock Orders")
""",
    "views/order.xml": """<odoo>
    <record id="order_form" model="ir.ui.view">
        <field name="model">shop.order</field>
        <field name="arch" type="xml">
            <form>
                <button name="button_validate" string="Validate" groups="shop.manager"/>
                <notebook>
                    <page string="Other Info" name="other">
                        <group string="Delivery" name="delivery">
                            <field name="date_done" string="Effective Date"
                                invisible="state != 'done'"/>
                        </group>
                    </page>
                </notebook>
            </form>
        </field>
    </record>
    <record id="settings_form" model="ir.ui.view">
        <field name="model">res.config.settings</field>
        <field name="arch" type="xml">
            <form><app string="Shop"><block title="Orders" id="orders">
                <setting help="No change once done"><field name="shop_lock"/></setting>
            </block></app></form>
        </field>
    </record>
    <record id="merge" model="ir.actions.server">
        <field name="name">Merge Orders</field>
        <field name="binding_model_id" ref="model_shop_order"/>
    </record>
    <record id="orders_action" model="ir.actions.act_window">
        <field name="name">Orders</field>
        <field name="res_model">shop.order</field>
    </record>
    <menuitem id="root" name="Shop">
        <menuitem id="orders" action="orders_action" groups="shop.manager"/>
    </menuitem>
</odoo>""",
    "tests/test_order.py": "class Hidden:\n    def button_validate(self): pass\n",
}
EXTRA = {
    "models/order.py": """
from odoo import fields, models

class Order(models.Model):
    _inherit = "shop.order"
    policy_note = fields.Char("Policy Note")

    def button_validate(self):
        return super().button_validate()
""",
    "views/order.xml": """<odoo>
    <record id="order_form_extra" model="ir.ui.view">
        <field name="model">shop.order</field>
        <field name="arch" type="xml">
            <field name="date_done" position="after"><field name="policy_note"/></field>
        </field>
    </record>
    <record id="settings_extra" model="ir.ui.view">
        <field name="model">res.config.settings</field>
        <field name="arch" type="xml">
            <xpath expr="//block[@id='orders']" position="inside">
                <setting string="Extra Lock"><field name="shop_extra"/></setting>
            </xpath>
        </field>
    </record>
</odoo>""",
}


def write_module(root: Path, name: str, files: dict[str, str]) -> None:
    (root / name).mkdir(parents=True)
    (root / name / "__manifest__.py").write_text("{}")
    for path, text in files.items():
        (root / name / path).parent.mkdir(parents=True, exist_ok=True)
        (root / name / path).write_text(text)


@pytest.fixture
def source(tmp_path: Path) -> Path:
    root = tmp_path / "addons"
    write_module(root, "shop", SHOP)
    write_module(root, "shop_extra", EXTRA)
    return root


@pytest.fixture
def index(source: Path) -> Index:
    return in_memory([source])


def label(index: Index, words: str, kind: str) -> Label:
    return index.labels(Search(words), kind, 1)[0]


def test_a_menu_has_its_path_and_who_sees_it(index: Index) -> None:
    menu = label(index, "orders", "menu")
    assert (menu.path, menu.info) == ("Shop > Orders", "shop.order seen by shop.manager")


def test_a_setting_has_the_path_of_the_page_another_module_added_it_to(index: Index) -> None:
    assert label(index, "lock orders", "setting").path == "Shop > Orders"
    assert label(index, "extra lock", "setting").path == "Shop > Orders"


def test_a_field_says_where_the_form_shows_it_and_when(index: Index) -> None:
    done = label(index, "date transfer", "field")
    assert done.path == "form > Other Info > Delivery"
    assert "hidden if state != 'done'" in done.info
    assert "On some screens: Effective Date" in done.info


def test_a_field_added_beside_another_is_in_the_same_place(index: Index) -> None:
    assert label(index, "policy note", "field").path == "form > Other Info > Delivery"


def test_a_field_without_a_label_shows_the_one_it_takes_its_value_from(index: Index) -> None:
    found = {one.name: one.label for one in index.labels(Search("limit"), "field", 5)}
    assert found["shop.order.limit"] == "Credit Limit"


def test_buttons_choices_and_the_actions_menu_are_known(index: Index) -> None:
    assert "only shop.manager" in label(index, "validate", "button").info
    assert "Options: Ordered; Delivered." in label(index, "policy", "field").info
    assert label(index, "merge", "action").path == "Actions, shop order"


def test_an_exact_name_gives_every_module_s_part_and_no_tests(index: Index) -> None:
    hits = [h for h in index.code(Search("shop.order.button_validate")) if "button" in h.name]
    assert {hit.module for hit in hits} == {"shop", "shop_extra"}
    assert not any("/tests/" in hit.place for hit in hits)


def test_words_inside_joined_names_are_found(index: Index) -> None:
    assert index.code(Search("validate button"))[0].name == "shop.order.button_validate"


def test_uses_gives_the_lines_with_the_name(index: Index) -> None:
    uses = {hit.name: hit.text for hit in index.uses("date_done")}
    assert uses["shop.order.button_validate"] == "self.date_done = fields.Datetime.now()"
    assert "order_form" in uses
    assert index.uses("date_do") == []


def test_no_part_of_a_long_method_is_lost(tmp_path: Path) -> None:
    body = "\n".join(f"        step_{i} = {i}" for i in range(LINES * 2))
    write_module(tmp_path, "long", {"models/a.py": f"class A:\n    def run(self):\n{body}\n"})
    hits = in_memory([tmp_path]).named("A.run")
    assert len(hits) == 3
    assert f"step_{LINES * 2 - 1}" in hits[-1].text


def test_words_with_quotes_or_only_common_ones_do_not_fail(index: Index) -> None:
    assert index.code(Search('the "of')) == []
    assert index.labels(Search('"valid" OR (', ()), "button", 3)


def test_an_answer_says_what_was_not_found(index: Index) -> None:
    wanted = look_up.Wanted("zebra", [Search("zebra", ("shop",))], ["zebra"])
    answer = look_up.version_text("20.0", index, wanted, 10_000)
    assert "nothing with these words" in answer
    assert '(nothing for "zebra" in shop)' in answer
    assert "zebra is used nowhere." in answer


def test_an_answer_stays_short_enough_to_be_read_at_once(tmp_path: Path) -> None:
    fields = "\n".join(f"    amount_{i} = fields.Float('Amount {i}')" for i in range(3000))
    write_module(tmp_path, "big", {"models/a.py": f"class A:\n    _name = 'a'\n{fields}\n"})
    wanted = look_up.Wanted("amount", [Search("amount")], ["amount_1"])
    answer = look_up.version_text("20.0", in_memory([tmp_path]), wanted, 10_000)
    assert len(answer) < 14_000


def test_the_last_look_up_says_to_answer(index: Index) -> None:
    def after(depth: str, done: int) -> str:
        return look_up.answer(look_up.Wanted("date"), depth, {"20.0": index}, "", done)

    assert "one more look-up" in after("balanced", 1)
    assert "Answer now" in after("balanced", 2)
    assert "one more look-up" in after("deeper", 2)
    assert "Answer now" in after("deeper", 3)


def test_the_client_s_setup_comes_first_and_the_answer_stays_short(index: Index) -> None:
    wanted = look_up.Wanted("date", [Search("date")])
    text = look_up.answer(wanted, "deeper", {"16.0": index, "20.0": index}, "OWN SETUP", 1)
    assert text.startswith("OWN SETUP")
    assert text.index("ODOO 16.0") < text.index("ODOO 20.0")
    assert len(text) <= look_up.LONGEST_ANSWER + 400


def test_a_moved_or_renamed_setting_is_not_called_gone(tmp_path: Path, index: Index) -> None:
    renamed = SHOP["views/order.xml"].replace('title="Orders"', 'title="Sales Orders"')
    write_module(tmp_path / "new", "shop", SHOP | {"views/order.xml": renamed})
    changes = compare.screen_changes(index, in_memory([tmp_path / "new"]), ["shop"])
    assert 'setting "Lock Orders" (Shop > Orders)' in changes
    assert '-> "Lock Orders" (Shop > Sales Orders)' in changes
    assert "Not in the new version" not in changes


class _ClientDatabase:
    """A database as its setup query and its counts of filled-in records tell it."""

    def __init__(self, folder: Path) -> None:
        self.label, self.version, self.extra_addons = "Client copy", "20.0", [str(folder)]
        self.asked: list[str] = []

    def database_info(self, _: str) -> "_ClientDatabase":
        return self

    def psql(self, _: str, sql: str) -> list[str]:
        self.asked.append(sql)
        if "count(*)" in sql:
            return ["3"]
        field = {
            "model": "shop.order",
            "name": "x_studio_requested",
            "type": "date",
            "relation": None,
            "label": {"en_US": "Requested Delivery"},
            "compute": None,
            "related": None,
            "table": "shop_order",
        }
        view = {"name": "Studio: order", "model": "shop.order", "arch": "x_studio_requested"}
        action = {"name": "Copy date", "model": "shop.order", "code": "r.x_studio_requested"}
        setup = {"fields": [field], "models": [], "views": [view], "actions": [action]}
        return [json.dumps(setup | {"modules": ["shop_extra", "sale"]})]


def test_the_client_s_own_setup_says_what_uses_a_field(source: Path) -> None:
    database = _ClientDatabase(source)
    searches = [Search("requested delivery"), Search("button_validate")]
    text = Customizations(database, "specs_x").text(searches)  # type: ignore[arg-type]
    assert '"Requested Delivery" (shop.order.x_studio_requested, date)' in text
    assert "filled in on 3 records; on the screens: Studio: order" in text
    assert "used by the automations: Copy date" in text
    assert "Custom modules installed: shop_extra" in text
    assert "return super().button_validate()" in text


def test_only_counts_are_read_of_records(source: Path) -> None:
    database = _ClientDatabase(source)
    Customizations(database, "specs_x").text([Search("requested delivery")])  # type: ignore[arg-type]
    assert all("ir_model_fields" in sql or "count(*)" in sql for sql in database.asked)


def test_what_can_refuse_a_change_comes_before_its_other_uses(tmp_path: Path) -> None:
    code = (
        "class T(models.Model):\n    _name = 'thing'\n\n"
        "    def show(self):\n        return self.unit_id\n\n"
        "    @api.constrains('unit_id')\n    def _check_unit(self):\n"
        "        raise ValidationError('used')\n"
    )
    write_module(tmp_path, "things", {"models/a.py": code})
    text = look_up.version_text(
        "20.0", in_memory([tmp_path]), look_up.Wanted(uses=("unit_id",)), 9000
    )
    assert text.index("_check_unit") < text.index("thing.show")


def test_what_the_found_code_calls_is_shown_or_said_to_be_missing(tmp_path: Path) -> None:
    long = "\n".join(f"        self.step_{i} = '{'x' * 120}'" for i in range(70))
    code = (
        "class T(models.Model):\n    _name = 'thing'\n\n"
        "    def close(self):\n        self._decide()\n        self._far()\n\n"
        "    def _decide(self):\n        return 'in place'\n\n"
        f"    def _far(self):\n{long}\n"
    )
    write_module(tmp_path, "things", {"models/a.py": code})
    wanted = look_up.Wanted(searches=[Search("thing.close")])
    short, whole = (
        look_up.version_text("20.0", in_memory([tmp_path]), wanted, budget)
        for budget in (8_000, 40_000)
    )
    assert "return 'in place'" in short
    assert "NOT SHOWN, so not seen: _far" in short
    assert "self.step_69" in whole


def test_a_field_named_in_a_search_brings_what_refuses_its_change(tmp_path: Path) -> None:
    code = (
        "class T(models.Model):\n    _name = 'thing'\n\n"
        "    @api.constrains('unit_id')\n    def _check_unit(self):\n"
        "        raise ValidationError('used')\n"
    )
    write_module(tmp_path, "things", {"models/a.py": code})
    wanted = look_up.Wanted(searches=[Search("thing.write unit_id")])
    assert "_check_unit" in look_up.version_text("20.0", in_memory([tmp_path]), wanted, 9000)
