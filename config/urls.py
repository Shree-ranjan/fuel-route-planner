from django.urls import path

from planner.views import route_map, route_plan

urlpatterns = [
    path("api/route/", route_plan, name="route-plan"),
    path("api/route/map/", route_map, name="route-map"),
]
