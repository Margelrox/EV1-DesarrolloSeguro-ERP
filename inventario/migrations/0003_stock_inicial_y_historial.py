from django.db import migrations


def initialize_stock(apps, schema_editor):
    Product = apps.get_model('inventario', 'Product')
    Warehouse = apps.get_model('inventario', 'Warehouse')
    Stock = apps.get_model('inventario', 'WarehouseStock')
    alias = schema_editor.connection.alias
    if Product.objects.using(alias).filter(stock__lt=0).exists():
        raise ValueError('Hay productos con stock negativo previo. Revisa esos datos antes de migrar.')
    products = Product.objects.using(alias).filter(stock__gt=0)
    if products.exists():
        warehouse = Warehouse.objects.using(alias).create(codigo='INICIAL', nombre='Existencias anteriores a bodegas')
        for product in products.iterator():
            Stock.objects.using(alias).create(producto_id=product.pk, bodega_id=warehouse.pk, cantidad=product.stock)


def protect_history(apps, schema_editor):
    """Bloquea UPDATE/DELETE sobre el historial de inventario.

    SQLite: triggers BEFORE con RAISE(ABORT). PostgreSQL (deploy EV4 en
    Render): función plpgsql que lanza excepción más triggers BEFORE FOR
    EACH ROW con los mismos nombres. La protección de integridad no
    depende del motor: ambas rutas bloquean la misma operación con el
    mismo mensaje.
    """
    vendor = schema_editor.connection.vendor
    if vendor == 'sqlite':
        for model in ('auditentry', 'movement'):
            for operation in ('UPDATE', 'DELETE'):
                schema_editor.execute(
                    f'CREATE TRIGGER inventario_{model}_no_{operation.lower()} '
                    f'BEFORE {operation} ON inventario_{model} '
                    "BEGIN SELECT RAISE(ABORT, 'El historial de inventario no se puede modificar ni borrar'); END;"
                )
    elif vendor == 'postgresql':
        schema_editor.execute(
            'CREATE OR REPLACE FUNCTION inventario_history_immutable() '
            'RETURNS trigger AS $func$ '
            'BEGIN '
            "RAISE EXCEPTION 'El historial de inventario no se puede modificar ni borrar'; "
            'RETURN NULL; '
            'END; '
            '$func$ LANGUAGE plpgsql'
        )
        for model in ('auditentry', 'movement'):
            for operation in ('update', 'delete'):
                schema_editor.execute(
                    f'CREATE TRIGGER inventario_{model}_no_{operation} '
                    f'BEFORE {operation.upper()} ON inventario_{model} '
                    'FOR EACH ROW EXECUTE FUNCTION inventario_history_immutable()'
                )
    else:
        raise ValueError(
            f'La protección de historial no tiene implementación para el '
            f'motor {vendor!r}. Agrega los triggers equivalentes antes de '
            'migrar (ver protect_history).'
        )


def unprotect_history(apps, schema_editor):
    vendor = schema_editor.connection.vendor
    if vendor == 'sqlite':
        for model in ('auditentry', 'movement'):
            for operation in ('update', 'delete'):
                schema_editor.execute(f'DROP TRIGGER IF EXISTS inventario_{model}_no_{operation}')
    elif vendor == 'postgresql':
        for model in ('auditentry', 'movement'):
            for operation in ('update', 'delete'):
                schema_editor.execute(
                    f'DROP TRIGGER IF EXISTS inventario_{model}_no_{operation} ON inventario_{model}'
                )
        schema_editor.execute('DROP FUNCTION IF EXISTS inventario_history_immutable()')


class Migration(migrations.Migration):
    dependencies = [('inventario', '0002_warehouse_product_codigo_barras_and_more')]
    operations = [
        migrations.RunPython(initialize_stock, migrations.RunPython.noop),
        migrations.RunPython(protect_history, unprotect_history),
    ]
