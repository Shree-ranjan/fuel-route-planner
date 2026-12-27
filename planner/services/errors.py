class PlannerError(Exception):
    """Base class. `status` is the HTTP status the API responds with."""

    status = 400
    code = "bad_request"


class LocationNotFound(PlannerError):
    code = "location_not_found"


class NoRoute(PlannerError):
    status = 422
    code = "no_route"


class NoFeasiblePlan(PlannerError):
    status = 422
    code = "no_feasible_fuel_plan"


class UpstreamError(PlannerError):
    status = 502
    code = "upstream_error"
