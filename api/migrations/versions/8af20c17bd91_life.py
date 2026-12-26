"""Per-user inbox with idempotent confirmations."""
from alembic import op
revision='8af20c17bd91'
down_revision='6727223d45f9'
branch_labels=None
depends_on=None

def upgrade():
    op.execute("""CREATE TABLE life_items (
    id uuid PRIMARY KEY, owner uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    title text NOT NULL, source text NOT NULL, due date NOT NULL,
    state varchar(12) NOT NULL DEFAULT 'active',
    created timestamptz NOT NULL DEFAULT now(),
    UNIQUE(owner,title,due))""")
    op.execute("CREATE INDEX life_due ON life_items(owner,state,due)")

def downgrade():
    op.drop_table("life_items")
