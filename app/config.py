from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    app_name: str = "QueryGuard"
    debug: bool = False
    database_url: str = "postgresql://user:password@localhost:5432/queryguard"
    redis_url: str = "redis://localhost:6379"
    gemini_api_key: str = ""
    nvidia_api_key: str = ""

    # Model strings are pinned, not aliases: cost records in LogWatch are
    # keyed on the exact model, so a silent upgrade would make cost figures
    # wrong with no signal. Deprecations are handled by changing these.
    gemini_model: str = "gemini-3.6-flash"
    nvidia_model: str = "nvidia/nemotron-3.5-bolt-e4b"

    # Shared generation settings, so both providers are compared fairly.
    # temperature=0 makes SQL generation deterministic.
    llm_temperature: float = 0.0
    llm_max_output_tokens: int = 2048
    secret_key: str = "your-secret-key-change-in-production"
    algorithm: str = "HS256"
    access_token_expire_minutes: int = 30
    aws_access_key_id: str = ""
    aws_secret_access_key: str = ""
    aws_region: str = "us-east-1"
    dynamodb_table: str = "queryguard-audit-logs"
    # Points at DynamoDB Local by default. Leave empty to use real AWS.
    dynamodb_endpoint_url: str = "http://localhost:8002"
    # OpenTelemetry
    otel_enabled: bool = True
    otel_service_name: str = "queryguard"
    otel_service_version: str = "0.1.0"
    otel_environment: str = "local"
    # Where spans go. console prints to stdout and needs nothing running;
    # otlp POSTs them (protobuf over HTTP) to the LogWatch Collector.
    # console is the default so QueryGuard runs standalone without
    # export errors; .env sets OTEL_EXPORTER=otlp when LogWatch is up.
    # 127.0.0.1, not localhost: the Collector port is published on IPv4
    # only, and localhost can resolve to IPv6 (::1) first.
    otel_exporter: str = "console"
    otel_exporter_otlp_endpoint: str = "http://127.0.0.1:4319/v1/traces"
    otel_exporter_otlp_timeout: float = 5.0
    # Prompt and completion text on spans. Off by default: capturing it
    # would put real content into the telemetry pipeline, which is the
    # thing this service exists to avoid.
    otel_capture_content: bool = False

    max_rows: int = 10000
    query_timeout: int = 30
    rate_limit_per_day: int = 100

    class Config:
        env_file = ".env"

settings = Settings()
