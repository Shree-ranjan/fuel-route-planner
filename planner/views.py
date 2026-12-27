from django.shortcuts import render
from rest_framework.decorators import api_view
from rest_framework.response import Response

from .serializers import RouteQuerySerializer, serialize_plan
from .services.errors import PlannerError
from .services.planner import plan_trip


def _plan(request):
    query = RouteQuerySerializer(data=request.GET)
    query.is_valid(raise_exception=True)
    data = query.validated_data
    return serialize_plan(plan_trip(data["start"], data["finish"]), data, request)


@api_view(["GET"])
def route_plan(request):
    """GET /api/route/?start=<place>&finish=<place>"""
    try:
        return Response(_plan(request))
    except PlannerError as exc:
        return Response({"error": exc.code, "detail": str(exc)}, status=exc.status)


@api_view(["GET"])
def route_map(request):
    """The same plan as an interactive map. Reuses the cached route."""
    try:
        return render(request, "planner/map.html", {"plan": _plan(request)})
    except PlannerError as exc:
        return Response({"error": exc.code, "detail": str(exc)}, status=exc.status)
