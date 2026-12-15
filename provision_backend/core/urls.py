
from django.urls import path
from .views import (
    LoginView, 
    OperatorLineStatusView, 
    CreateAlerteView,
    DashboardLinesStatusView,
    SupervisorCountingView,
    TogglePauseView,
    SupervisorAlertsView,
    TakeAlertView,
    ResolveAlertView,
    # Statistics views
    StatisticsOverviewView,
    StatisticsOEETrendView,
    StatisticsParetoView,
    StatisticsTMRTrendView
)

urlpatterns = [
    # Authentication
    path("login/", LoginView.as_view(), name="login"),
    
    # Operator endpoints
    path("operator/line-status/", OperatorLineStatusView.as_view(), name="operator-line-status"),
    path("operator/alerts/", CreateAlerteView.as_view(), name="create-alert"),
    
    # Dashboard endpoints
    path("dashboard/lines-status/", DashboardLinesStatusView.as_view(), name="dashboard-lines-status"),
    
    # Supervisor endpoints
    path("supervisor/counting/", SupervisorCountingView.as_view(), name="supervisor-counting"),
    path("supervisor/pause/toggle/", TogglePauseView.as_view(), name="toggle-pause"),
    path("supervisor/alerts/", SupervisorAlertsView.as_view(), name="supervisor-alerts"),
    path("supervisor/alerts/<int:alert_id>/take/", TakeAlertView.as_view(), name="take-alert"),
    path("supervisor/alerts/<int:alert_id>/resolve/", ResolveAlertView.as_view(), name="resolve-alert"),
    
    # Statistics endpoints
    path("statistics/overview/", StatisticsOverviewView.as_view(), name="statistics-overview"),
    path("statistics/oee-trend/", StatisticsOEETrendView.as_view(), name="statistics-oee-trend"),
    path("statistics/pareto/", StatisticsParetoView.as_view(), name="statistics-pareto"),
    path("statistics/tmr-trend/", StatisticsTMRTrendView.as_view(), name="statistics-tmr-trend"),
]