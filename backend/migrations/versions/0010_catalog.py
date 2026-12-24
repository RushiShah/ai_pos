from alembic import op

from app.core.rls import enable_rls

revision = "0010"
down_revision = "0009"

COMMON = """id uuid PRIMARY KEY, created_at timestamptz NOT NULL,
    tenant_id uuid NOT NULL REFERENCES tenants(id), UNIQUE (tenant_id, id)"""


def ref(column: str, table: str) -> str:
    return f"FOREIGN KEY (tenant_id, {column}) REFERENCES {table} (tenant_id, id)"


def upgrade():
    tables = {
        "categories": f"name text NOT NULL, parent_id uuid, {ref('parent_id', 'categories')}",
        "brands": "name text NOT NULL",
        "units": f"name text NOT NULL, code text NOT NULL, base_unit_id uuid, factor numeric(12,3), "
                 f"{ref('base_unit_id', 'units')}",
        "products": f"""name text NOT NULL, description text NOT NULL DEFAULT '', type text NOT NULL,
            sku text, internal_ref text, category_id uuid, brand_id uuid, unit_id uuid, tax_category_id uuid,
            parent_id uuid, tags text[] NOT NULL DEFAULT '{{}}', attributes jsonb NOT NULL DEFAULT '{{}}',
            price numeric(19,4) NOT NULL CHECK (price >= 0), cost numeric(19,4), min_price numeric(19,4),
            max_price numeric(19,4), track_stock boolean NOT NULL,
            unavailable_branch_ids uuid[] NOT NULL DEFAULT '{{}}', image_type text, archived_at timestamptz,
            {ref('category_id', 'categories')}, {ref('brand_id', 'brands')}, {ref('unit_id', 'units')},
            {ref('tax_category_id', 'tax_categories')}, {ref('parent_id', 'products')}""",
        "barcodes": f"product_id uuid NOT NULL, code text NOT NULL, UNIQUE (tenant_id, code), "
                    f"{ref('product_id', 'products')}",
        "bundle_components": f"""bundle_id uuid NOT NULL, product_id uuid NOT NULL,
            quantity numeric(12,3) NOT NULL CHECK (quantity > 0), group_name text,
            {ref('bundle_id', 'products')}, {ref('product_id', 'products')}""",
    }
    for name, columns in tables.items():
        op.execute(f"CREATE TABLE {name} ({COMMON}, {columns})")
        enable_rls(op, name)
    op.execute("CREATE UNIQUE INDEX ON products (tenant_id, lower(sku))")
    op.execute("CREATE INDEX ON products (tenant_id, name)")
    op.execute("CREATE INDEX ON barcodes (tenant_id, product_id)")
