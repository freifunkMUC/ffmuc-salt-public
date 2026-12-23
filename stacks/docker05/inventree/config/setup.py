# Groups, rights and basic structure, safe to run again:
#   docker exec -i inventree-server-1 sh -c 'cd src/backend/InvenTree && python3 manage.py shell' < setup.py
# Then restart the server: InvenTree turns the rules into permissions only at its start, not in this shell.
from django.contrib.auth.models import Group
from stock.models import StockLocation
from users.models import RuleSet
from users.ruleset import RULESET_NAMES

READ = {"part_category", "part", "stock_location", "stock", "purchase_order"}
# InvenTree rights per area: view, add, change, delete. Nobody but the emergency account deletes.
for name, write in (("lesen", False), ("pflege", True)):
    group, _ = Group.objects.get_or_create(name=name)
    for rule_name in RULESET_NAMES:
        rule, _ = RuleSet.objects.get_or_create(group=group, name=rule_name)
        on = rule.name in READ
        rule.can_view, rule.can_add, rule.can_change, rule.can_delete = (
            on,
            on and write,
            on and write,
            False,
        )
        rule.save()
for path in ("Wien", "München", "Lager", "Ausgeliehen"):
    StockLocation.objects.get_or_create(
        name=path, parent=None, defaults={"structural": path == "Ausgeliehen"}
    )
for group in Group.objects.filter(name__in=("lesen", "pflege")):
    print(
        group.name,
        sorted(
            f"{r.name}:{'v' * r.can_view}{'a' * r.can_add}{'c' * r.can_change}{'d' * r.can_delete}"
            for r in group.rule_sets.all()
            if r.can_view
        ),
    )
print("locations", StockLocation.objects.count())
