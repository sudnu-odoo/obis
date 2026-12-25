# ruff: noqa: E501
"""What a model's views hold, read from Odoo's own view definitions."""

import os
from typing import Any

import pytest

from obis.mcp.views import Rpc, catalog, read

FORM = """<form>
<header>
  <button name="action_confirm" string="Confirm" type="object" invisible="state not in ('draft', 'sent')"/>
  <button name="action_cancel" type="object" string="Cancel"/>
  <button name="action_view_invoice" type="object" class="oe_stat_button"><field name="invoice_count" widget="statinfo" string="Invoices"/></button>
  <button name="action_preview" type="object"><span>Customer Preview</span></button>
  <field name="state" widget="statusbar"/>
</header>
<sheet>
  <group>
    <field name="partner_id"/>
    <field name="validity_date" invisible="state in ('sale', 'cancel')"/>
    <field name="company_id" invisible="1"/>
  </group>
  <notebook>
    <page string="Order Lines" name="order_lines">
      <field name="order_line">
        <list>
          <field name="product_id"/>
          <field name="discount" optional="hide"/>
          <field name="qty_invoiced" column_invisible="parent.state != 'sale'"/>
          <field name="display_type" column_invisible="True"/>
        </list>
      </field>
    </page>
    <page string="Other Info" name="other_information">
      <field name="client_order_ref"/>
    </page>
  </notebook>
</sheet>
</form>"""


def sale_order() -> dict[str, Any]:
    return {
        "views": {
            "form": {"arch": FORM},
            "list": {
                "arch": '<list><field name="name"/><field name="amount_total" optional="show"/></list>'
            },
        },
        "models": {
            "sale.order": {
                "fields": {
                    "state": {"string": "Status", "type": "selection"},
                    "partner_id": {"string": "Customer", "type": "many2one"},
                    "validity_date": {"string": "Expiration", "type": "date"},
                    "company_id": {"string": "Company", "type": "many2one"},
                    "order_line": {
                        "string": "Order Lines",
                        "type": "one2many",
                        "relation": "sale.order.line",
                    },
                    "client_order_ref": {"string": "Customer Reference", "type": "char"},
                    "name": {"string": "Order Reference", "type": "char"},
                    "amount_total": {"string": "Total", "type": "monetary"},
                }
            },
            "sale.order.line": {
                "fields": {
                    "product_id": {"string": "Product", "type": "many2one"},
                    "discount": {"string": "Disc.%", "type": "float"},
                    "qty_invoiced": {"string": "Invoiced", "type": "float"},
                    "display_type": {"string": "Display Type", "type": "selection"},
                }
            },
        },
    }


def test_every_field_button_tab_and_column_comes_with_its_label_and_where_it_is() -> None:
    text = catalog("sale.order", sale_order(), [])
    for line in [
        "\nbutton:action_confirm \"Confirm\" (hidden when state not in ('draft', 'sent'))",
        'button:action_cancel "Cancel"',
        'button:action_view_invoice "Invoices"',
        'button:action_preview "Customer Preview"',
        'field:partner_id "Customer"',
        "field:validity_date \"Expiration\" (hidden when state in ('sale', 'cancel'))",
        '\ntab "Other Info"\n  field:client_order_ref "Customer Reference"',
        '\ntab "Order Lines"\n  field:order_line "Order Lines"\n    column:product_id "Product"',
        '    column:discount "Disc.%" (optional)',
        "    column:qty_invoiced \"Invoiced\" (hidden when parent.state != 'sale')",
        'column:amount_total "Total"',
    ]:
        assert line in text, f"missing {line!r} in:\n{text}"
    assert "company_id" not in text, "always hidden: left out"
    assert "display_type" not in text, "always hidden: left out"


def test_what_only_some_users_or_a_setting_show_is_listed_apart() -> None:
    gated = [("column:discount", "Discount on lines")]
    views = sale_order()
    # As admin without the setting, Odoo leaves the column out of the view.
    views["views"]["form"]["arch"] = FORM.replace('<field name="discount" optional="hide"/>', "")
    text = catalog("sale.order", views, gated)
    assert 'only with "Discount on lines": column:discount' in text, text


def test_a_long_condition_is_cut_and_a_hidden_block_left_out() -> None:
    views = sale_order()
    condition = "state != 'sale' or\n        " + " or ".join(f"count_{i} == 0" for i in range(20))
    views["views"]["form"]["arch"] = f"""<form>
      <button name="action_cancel" string="Cancel" invisible="{condition}"/>
      <button name="action_cancel" string="Cancel" invisible="{condition}"/>
      <group invisible="1"><field name="partner_id"/></group>
    </form>"""
    lines = catalog("sale.order", views, []).splitlines()
    cancel = [line for line in lines if "action_cancel" in line]
    assert len(cancel) == 1 and len(cancel[0]) < 210, cancel
    assert "hidden when state != 'sale' or count_0 == 0" in cancel[0]
    assert not any("partner_id" in line for line in lines)


class FakeRpc(Rpc):
    """Answers `get_views` with `sale_order()` and the stored archs with a gated column."""

    def __init__(self) -> None:
        super().__init__("http://odoo/jsonrpc", "demo", 2)
        self.calls: list[tuple[str, str]] = []

    def execute(self, model: str, method: str, args: list[Any], kwargs: dict[str, Any]) -> Any:
        self.calls.append((model, method))
        if method == "get_views":
            views = sale_order()
            views["views"]["tree"] = views["views"].pop("list")
            return views
        if model == "ir.ui.view":
            arch = '<tree><field name="discount" groups="!base.group_portal,product.group_discount_per_so_line"/></tree>'
            return [{"arch_db": arch}]
        if model == "ir.model.data":
            return [{"res_id": 7}]
        if model == "ir.actions.act_window":
            return [{"path": "orders"}]
        if model == "sale.order":
            return [{"id": 3, "display_name": "S00003"}]
        return [{"name": "Discount on lines"}]


def test_read_names_the_setting_behind_a_gated_column_and_uses_tree_before_18() -> None:
    rpc = FakeRpc()
    text = read(rpc, "sale.order", "17.0")
    assert 'column:amount_total "Total"' in text, text
    assert 'column:discount "Disc.%"' in text, text
    assert ("res.groups", "read") in rpc.calls


def test_read_ends_with_the_pages_and_some_records() -> None:
    text = read(FakeRpc(), "sale.order", "20.0")
    assert text.endswith('pages: /odoo/orders/<id>\nrecords: 3 "S00003"'), text


@pytest.mark.live
def test_real_odoo_views_list_what_the_screens_hold() -> None:
    """On a real local Odoo 19 with sale_management and purchase (demo data): set
    ODOO_URL and ODOO_DB to run it."""
    url, db = os.environ.get("ODOO_URL"), os.environ.get("ODOO_DB")
    if not url or not db:
        pytest.skip("set ODOO_URL and ODOO_DB to a local Odoo 19 with demo data")
    rpc = Rpc.login(url, db)
    text = "\n\n".join(read(rpc, m, "19.0") for m in ["sale.order", "purchase.order"])
    assert "button:action_confirm" in text, text
    assert '  field:client_order_ref "Customer Reference"' in text, text
    assert "column:discount" in text, text
