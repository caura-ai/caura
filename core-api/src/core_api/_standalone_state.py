"""Shared standalone-mode state. Imported by both auth.py and standalone.py to avoid circular deps."""

# Module-level tenant_id set by init_standalone() at startup
standalone_tenant_id: str | None = None
