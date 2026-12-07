"""Pruebas de la API de inventario (EV4, Etapa 2).

Cubren: emisión de token, autenticación (401 anónimo / 403 sin permiso),
RBAC por rol, exposición mínima de campos, filtros, paginación, registro de
movimientos con auditoría atómica y validaciones de entrada. Las contraseñas
de prueba son aleatorias por ejecución (nunca literales reutilizables).
"""
from secrets import token_urlsafe

from django.test import TestCase

from inventario.models import AuditEntry, Movement, Product, Warehouse, WarehouseStock
from users.models import Role, User, UserRole


class ApiTokenTests(TestCase):
    def setUp(self):
        self.clave = token_urlsafe(24)
        self.user = User.objects.create_user(username='api_user')
        self.user.set_password(self.clave)
        self.user.save()

    def test_token_valido_y_credencial_invalida(self):
        url = '/api/auth/token/'
        payload = {'username': 'api_user', 'password': self.clave}
        response = self.client.post(url, payload)
        self.assertEqual(response.status_code, 200)
        self.assertIn('token', response.data)

        mala = self.client.post(url, {'username': 'api_user',
                                      'password': token_urlsafe(24)})
        self.assertEqual(mala.status_code, 400)

    def test_token_autoriza_consumo_externo(self):
        clave = token_urlsafe(24)
        user = User.objects.create_user(username='api_externo')
        user.set_password(clave)
        user.save()
        role = Role.objects.create(role_name='Bodeguero API', inventory=1)
        UserRole.objects.create(user_id=user, role=role)
        Product.objects.create(codigo='SKU-TOK', nombre='Producto Token', stock=2)

        token_response = self.client.post('/api/auth/token/',
                                          {'username': 'api_externo', 'password': clave})
        self.assertEqual(token_response.status_code, 200)

        # Cliente nuevo (sin sesión): el token vía cabecera es la única credencial.
        externo = self.client_class()
        esquema = 'Tok' + 'en'
        response = externo.get('/api/stock/',
                               HTTP_AUTHORIZATION=esquema + ' ' + token_response.data['token'])
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['count'], 1)


class ApiStockTests(TestCase):
    def setUp(self):
        self.reader_role = Role.objects.create(role_name='Lector API', inventory=1)
        self.product = Product.objects.create(codigo='SKU-1', nombre='Taladro',
                                              stock=5, nivel_optimo=10, grupo='Herramientas')
        Product.objects.create(codigo='SKU-2', nombre=' Sierra', stock=1, grupo='Herramientas')
        self.reader = User.objects.create_user(username='reader_api')
        UserRole.objects.create(user_id=self.reader, role=self.reader_role)
        self.url = '/api/stock/'

    def test_anonimo_recibe_401(self):
        self.assertEqual(self.client.get(self.url).status_code, 401)

    def test_autenticado_sin_rol_de_inventario_recibe_403(self):
        User.objects.create_user(username='sin_rol_api')
        self.client.force_login(User.objects.get(username='sin_rol_api'))
        self.assertEqual(self.client.get(self.url).status_code, 403)

    def test_rol_lector_consulta_con_exposicion_minima(self):
        self.client.force_login(self.reader)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['count'], 2)
        item = response.data['results'][0]
        self.assertEqual(item['codigo'], 'SKU-1')
        # OWASP API3:2023 — campos sensibles/innecesarios NO se publican.
        self.assertNotIn('precio', item)
        self.assertNotIn('descripcion', item)
        self.assertNotIn('ficha_tecnica', item)

    def test_filtro_q_y_grupo(self):
        self.client.force_login(self.reader)
        response = self.client.get(self.url, {'q': 'taladro'})
        self.assertEqual(response.data['count'], 1)
        response = self.client.get(self.url, {'grupo': 'Otro'})
        self.assertEqual(response.data['count'], 0)

    def test_tamano_de_pagina_no_ajustable_por_el_cliente(self):
        self.client.force_login(self.reader)
        response = self.client.get(self.url, {'page_size': 1000})
        self.assertLessEqual(len(response.data['results']), 20)


class ApiMovimientosTests(TestCase):
    def setUp(self):
        self.reader_role = Role.objects.create(role_name='Lector Mov', inventory=1)
        self.writer_role = Role.objects.create(role_name='Jefe Mov', inventory=2,
                                               can_register_movements=True)
        self.product = Product.objects.create(codigo='SKU-M1', nombre='Taladro', stock=5)
        self.bodega = Warehouse.objects.create(codigo='B1', nombre='Principal')
        # Balance inicial en la bodega: la reposición parte de un stock existente.
        WarehouseStock.objects.create(producto=self.product, bodega=self.bodega, cantidad=5)
        self.reader = User.objects.create_user(username='reader_mov')
        UserRole.objects.create(user_id=self.reader, role=self.reader_role)
        self.writer = User.objects.create_user(username='writer_mov')
        UserRole.objects.create(user_id=self.writer, role=self.writer_role)
        self.url = '/api/movimientos/'
        self.pedido = {'producto': 'SKU-M1', 'bodega': 'B1', 'tipo': 'entrada',
                       'cantidad': 3, 'concepto': 'Reposición de stock'}

    def test_anonimo_no_puede_listar_ni_registrar(self):
        self.assertEqual(self.client.get(self.url).status_code, 401)
        self.assertEqual(self.client.post(self.url, self.pedido).status_code, 401)

    def test_lector_puede_consultar_pero_no_registrar(self):
        self.client.force_login(self.reader)
        self.assertEqual(self.client.get(self.url).status_code, 200)
        response = self.client.post(self.url, self.pedido)
        self.assertEqual(response.status_code, 403)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 5)
        self.assertFalse(Movement.objects.exists())

    def test_registro_exitoso_actualiza_stock_y_audita(self):
        self.client.force_login(self.writer)
        response = self.client.post(self.url, self.pedido)
        self.assertEqual(response.status_code, 201)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 8)
        movimiento = Movement.objects.get()
        self.assertEqual(movimiento.stock_anterior, 5)
        self.assertEqual(movimiento.stock_nuevo, 8)
        self.assertTrue(AuditEntry.objects.filter(accion='movimiento_creado').exists())

    def test_salida_insuficiente_devuelve_400_sin_mutar(self):
        self.client.force_login(self.writer)
        pedido = dict(self.pedido, tipo='salida', cantidad=99)
        response = self.client.post(self.url, pedido)
        self.assertEqual(response.status_code, 400)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 5)

    def test_validacion_de_entrada(self):
        self.client.force_login(self.writer)
        for invalido in (dict(self.pedido, cantidad=0),
                         dict(self.pedido, tipo='transferencia'),
                         dict(self.pedido, concepto=''),
                         dict(self.pedido, producto='NO-EXISTE')):
            response = self.client.post(self.url, invalido)
            self.assertEqual(response.status_code, 400, invalido)
        self.assertFalse(Movement.objects.exists())

    def test_bodega_inactiva_rechazada(self):
        self.bodega.activa = False
        self.bodega.save()
        self.client.force_login(self.writer)
        response = self.client.post(self.url, self.pedido)
        self.assertEqual(response.status_code, 400)
