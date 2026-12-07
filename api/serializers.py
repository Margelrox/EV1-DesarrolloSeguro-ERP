"""Serializers de la API de inventario (EV4, Etapa 2).

Los serializers exponen SOLO los campos necesarios (lista blanca): el precio,
la descripción y la ficha técnica del producto no se publican por la API
(exposición mínima de datos, OWASP API3:2023).
"""
from rest_framework import serializers

from inventario.models import Movement, Product


class ProductStockSerializer(serializers.ModelSerializer):
    """Subconjunto público del producto: identificación y stock."""

    class Meta:
        model = Product
        fields = ['codigo', 'nombre', 'grupo', 'subgrupo', 'stock', 'nivel_optimo']


class MovementSerializer(serializers.ModelSerializer):
    """Movimiento tal como se registra en auditoría (solo lectura)."""

    class Meta:
        model = Movement
        fields = ['id', 'producto', 'bodega', 'tipo', 'cantidad', 'concepto',
                  'usuario', 'fecha', 'stock_anterior', 'stock_nuevo']


class MovementCreateSerializer(serializers.Serializer):
    """Entrada validada para el registro de inventario (POST /api/movimientos/).

    La validación de reglas de negocio (stock disponible, límites, bodega
    activa) la aplica inventario.services.register_movement de forma atómica;
    aquí se valida la forma del pedido antes de llegar al servicio.
    """

    producto = serializers.CharField(max_length=50)
    bodega = serializers.CharField(max_length=20)
    tipo = serializers.ChoiceField(choices=Movement.TIPOS)
    cantidad = serializers.IntegerField(min_value=1, max_value=2147483647)
    concepto = serializers.CharField(max_length=200)
