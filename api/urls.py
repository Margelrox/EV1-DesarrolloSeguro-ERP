"""Rutas de la API bajo /api/ (ver sitio/urls.py)."""
from django.urls import path
from rest_framework.authtoken.views import ObtainAuthToken

from .views import MovimientosView, StockView

urlpatterns = [
    path('auth/token/', ObtainAuthToken.as_view(), name='api-token'),
    path('stock/', StockView.as_view(), name='api-stock'),
    path('movimientos/', MovimientosView.as_view(), name='api-movimientos'),
]
