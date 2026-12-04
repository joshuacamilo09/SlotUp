"""registo de auditoria: security_events

Uma linha por evento de segurança (login, falhas, bloqueios, troca e recuperação de
palavra-passe, 2FA, ações do admin): quem, o quê, quando e de onde.

* user_id SEM chave estrangeira para users: o registo fica mesmo que o utilizador
  seja apagado. É histórico, e o histórico não se apaga junto.
* Só de acrescentar (append-only): um trigger recusa UPDATE, DELETE e TRUNCATE. Nem um
  bug nem alguém com acesso à aplicação consegue alterar ou apagar o rasto.
  Limitação: o dono da tabela (auth_user) ainda pode apagar o trigger. Em produção,
  a tabela seria de outro utilizador do banco, e o auth_user só teria INSERT e SELECT.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "security_events",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("event", sa.String(40), nullable=False),           # ex.: PASSWORD_CHANGED
        sa.Column("user_id", sa.Uuid(), nullable=True),             # a quem aconteceu (sem FK, ver acima)
        sa.Column("user_email", sa.String(255), nullable=True),     # também quando o email não existe
        sa.Column("actor_id", sa.Uuid(), nullable=True),            # quem fez, se não foi o próprio (o admin)
        sa.Column("ip", sa.String(45), nullable=True),              # 45 caracteres: cabe um IPv6
        sa.Column("user_agent", sa.String(300), nullable=True),     # navegador e sistema
        sa.Column("request_id", sa.String(64), nullable=True),      # o código do pedido (X-Request-ID)
        sa.Column("details", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
    )
    # As pesquisas mais comuns: "o que aconteceu a este utilizador" e "o que aconteceu agora"
    op.create_index("security_events_user_time", "security_events", ["user_id", sa.text("created_at DESC")])
    op.create_index("security_events_time", "security_events", [sa.text("created_at DESC")])

    # Só de acrescentar: qualquer UPDATE, DELETE ou TRUNCATE dá erro
    op.execute("""
        CREATE FUNCTION security_events_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'security_events só aceita INSERT (% recusado)', TG_OP;
        END
        $$
    """)
    op.execute("""
        CREATE TRIGGER security_events_no_update_delete
        BEFORE UPDATE OR DELETE ON security_events
        FOR EACH ROW EXECUTE FUNCTION security_events_append_only()
    """)
    op.execute("""
        CREATE TRIGGER security_events_no_truncate
        BEFORE TRUNCATE ON security_events
        FOR EACH STATEMENT EXECUTE FUNCTION security_events_append_only()
    """)


def downgrade() -> None:
    op.execute("DROP TABLE security_events")  # leva os triggers junto
    op.execute("DROP FUNCTION security_events_append_only()")