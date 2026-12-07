"""Endpoints REST del módulo de inventario.

Autenticación: token estático (`Authorization: Token <clave>`, emitido en
`/api/auth/token/`) para clientes externos/móviles, o sesión de navegador.
Cada vista re-verifica el permiso con `users.permissions.get_user_access`,
de modo que un rol revocado surte efecto desde la siguiente petición (igual
que en el módulo web). Los filtros usan ORM parametrizado (sin SQL crudo).
"""
from django.core.exceptions import ValidationError
from django.db.models import Q
from rest_framework import status
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import BasePermission
from rest_framework.response import Response
from rest_framework.views import APIView

from inventario.models import Movement, Product, Warehouse
from inventario.services import register_movement
from users.permissions import get_user_access

from .serializers import MovementCreateSerializer, MovementSerializer, ProductStockSerializer


class InventarioPagination(PageNumberPagination):
    """Paginación fija: el tamaño de página NO es ajustable por el cliente
    (anti-abuso de consumo, OWASP API4:2023)."""

    page_size = 20
    page_size_query_param = None


class PuedeVerInventario(BasePermission):
    """Permiso de lectura del módulo (nivel inventory >= 1)."""

    def has_permission(self, request, view):
        user = request.user
        return bool(user and user.is_authenticated
                    and get_user_access(user)['view_products'])


class PuedeRegistrarMovimientos(BasePermission):
    """Permiso de escritura (inventory >= 1 y can_register_movements)."""

    def has_permission(self, request, view):
        user = request.user
        return bool(user and user.is_authenticated
                    and get_user_access(user)['register_movements'])


class StockView(APIView):
    """GET /api/stock/ — consulta de stock con filtros y paginación.

    Filtros opcionales: `q` (código o nombre), `grupo`.
    """

    permission_classes = [PuedeVerInventario]

    def get(self, request):
        products = Product.objects.all().order_by('codigo')  # orden determinista para paginar
        query = request.query_params.get('q', '').strip()
        if query:
            products = products.filter(Q(codigo__icontains=query) | Q(nombre__icontains=query))
        grupo = request.query_params.get('grupo', '').strip()
        if grupo:
            products = products.filter(grupo=grupo)
        paginator = InventarioPagination()
        page = paginator.paginate_queryset(products, request, view=self)
        serializer = ProductStockSerializer(page, many=True)
        return paginator.get_paginated_response(serializer.data)


class MovimientosView(APIView):
    """GET /api/movimientos/ (consulta) y POST /api/movimientos/ (registro).

    Filtros opcionales del GET: `producto` (código), `bodega` (código), `tipo`.
    El POST registra un movimiento mediante el servicio atómico con auditoría;
    requiere el permiso `register_movements` (los lectores reciben 403).
    """

    permission_classes = [PuedeVerInventario]

    def get_permissions(self):
        if self.request.method == 'POST':
            return [PuedeRegistrarMovimientos()]
        return super().get_permissions()

    def get(self, request):
        movements = Movement.objects.select_related('producto', 'bodega', 'usuario')
        codigo = request.query_params.get('producto', '').strip()
        if codigo:
            movements = movements.filter(producto__codigo=codigo)
        bodega = request.query_params.get('bodega', '').strip()
        if bodega:
            movements = movements.filter(bodega__codigo=bodega)
        tipo = request.query_params.get('tipo', '').strip()
        if tipo:
            movements = movements.filter(tipo=tipo)
        paginator = InventarioPagination()
        page = paginator.paginate_queryset(movements, request, view=self)
        serializer = MovementSerializer(page, many=True)
        return paginator.get_paginated_response(serializer.data)

    def post(self, request):
        serializer = MovementCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        producto = Product.objects.filter(codigo=data['producto']).first()
        if producto is None:
            return Response({'producto': 'No existe un producto con ese código.'},
                            status=status.HTTP_400_BAD_REQUEST)
        bodega = Warehouse.objects.filter(codigo=data['bodega']).first()
        if bodega is None:
            return Response({'bodega': 'No existe una bodega con ese código.'},
                            status=status.HTTP_400_BAD_REQUEST)
        try:
            movimiento = register_movement(
                request,
                producto=producto,
                bodega=bodega,
                tipo=data['tipo'],
                cantidad=data['cantidad'],
                concepto=data['concepto'],
            )
        except ValidationError as exc:
            return Response({'detail': exc.messages}, status=status.HTTP_400_BAD_REQUEST)
        return Response(MovementSerializer(movimiento).data, status=status.HTTP_201_CREATED)
