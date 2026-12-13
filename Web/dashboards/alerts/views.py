"""Alert pages.

    control_room      /control-room/   duty operator: waiting alerts, countdowns, history
    guard_dashboard   /guard/          security guard: countdowns at my sites

The buttons on these pages call alerts/api.py.
"""
from django.shortcuts import render

from ..core.access import role_required
from ..core.roles import Role
from . import queries


@role_required(Role.DUTY_OPERATOR)
def control_room(request):
    selected = request.GET.get("alert", "")
    context = queries.control_room_board(int(selected) if selected.isdigit() else None)
    context["active"] = "control_room"
    return render(request, "dashboards/control_room.html", context)


@role_required(Role.SECURITY_GUARD)
def guard_dashboard(request):
    return render(request, "dashboards/guard_dashboard.html", {
        "active": "guard", "alerts": queries.alerts_for_guard(request.user),
    })
