"""A new model has two names: the prototype's ("x_expense_request", which the local
database uses) and its real one ("expense.request", which the notes tell). A plan may use
either anywhere; here every place that reaches the database gets the prototype's."""

from .schema import NewField, Screen, SpecPlan


def use_prototype_names(plan: SpecPlan) -> None:
    proto = plan.prototype
    if proto is None:
        return
    # A new model may be told as an existing one it changes ("hr.expense" as the lines of
    # a request): where Odoo's own page shows that name, it means Odoo's own model.
    screens = [sc for s in plan.sections for sc in s.screens]
    existing = {sc.model for sc in screens if not sc.page.startswith("model:")}
    names = {
        m.technical: m.model for m in proto.models if m.technical and m.technical not in existing
    }
    if not names:
        return
    for part in (*proto.fields, *proto.buttons, *proto.shows, *proto.moves):
        part.model = names.get(part.model, part.model)
    for f in proto.fields:
        f.relation = names.get(f.relation, f.relation) if f.relation else None
    for screen in screens:
        _rename_on_screen(screen, names)


def _rename_on_screen(screen: Screen, names: dict[str, str]) -> None:
    if screen.model:
        screen.model = names.get(screen.model, screen.model)
    if screen.page.startswith("model:"):
        model, slash, record = screen.page.removeprefix("model:").partition("/")
        screen.page = f"model:{names.get(model, model)}{slash}{record}"
    if screen.scenario is not None and screen.scenario.open_form:
        wizard = screen.scenario.open_form
        screen.scenario.open_form = names.get(wizard, wizard)
    for f in screen.new_fields:
        _rename_owner(f, names)


def _rename_owner(f: NewField, names: dict[str, str]) -> None:
    """ "float on loan.line": the lines the field is on. What a relation points to keeps
    its real name, which its note tells."""
    kind, on, owner = f.field_type.partition(" on ")
    if on:
        f.field_type = f"{kind} on {names.get(owner.strip(), owner.strip())}"
