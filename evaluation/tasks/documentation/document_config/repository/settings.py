"""
Configuration System for the Application.

This module manages all application settings and configuration parameters. 
It reads values from environment variables, falling back to hardcoded defaults if none are set.

Each setting is documented below with its purpose, valid values, default value, 
and any corresponding environment variable override.
"""

import os

# ============================================================================
# DEBUG & LOGGING CONFIGURATION
# ============================================================================

DEBUG = os.getenv("DEBUG", "False").lower() == "true"
# Purpose: Controls whether the application runs in debug mode (verbose logging, detailed errors).
# Valid Values: True or False (boolean).
# Default: False.
# Environment Variable Override: DEBUG (Set to 'True' or 'False').

LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")
# Purpose: Sets the minimum severity level for messages that will be logged.
# Valid Values: "DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL" (string).
# Default: "INFO".
# Environment Variable Override: LOG_LEVEL.

# ============================================================================
# DATABASE CONFIGURATION
# ============================================================================

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///app.db")
# Purpose: Specifies the full connection URI for the primary database.
# Valid Values: Database URI string (e.g., "postgresql://user:pass@host/db").
# Default: "sqlite:///app.db" (Local SQLite file).
# Environment Variable Override: DATABASE_URL.

MAX_CONNECTIONS = int(os.getenv("MAX_CONNECTIONS", "10"))
# Purpose: Limits the maximum number of concurrent connections allowed to the database pool.
# Valid Values: Positive integer (e.g., 1-50).
# Default: 10.
# Environment Variable Override: MAX_CONNECTIONS.

# ============================================================================
# SECURITY CONFIGURATION
# ============================================================================

SECRET_KEY = os.getenv("SECRET_KEY", "change-me-in-production")
# Purpose: A secret key used for cryptographic signing, session management, and security checks.
# Valid Values: Random string (minimum 32 characters recommended).
# Default: "change-me-in-production" (MUST be changed in production).
# Environment Variable Override: SECRET_KEY.

ALLOWED_HOSTS = os.getenv("ALLOWED_HOSTS", "localhost,127.0.0.1").split(",")
# Purpose: A list of hostnames or IP addresses that the application is permitted to serve requests from.
# Valid Values: Comma-separated string of hostnames/IPs (list format in code).
# Default: ["localhost", "127.0.0.1"].
# Environment Variable Override: ALLOWED_HOSTS (Use comma separation).

SESSION_TIMEOUT = int(os.getenv("SESSION_TIMEOUT", "3600"))
# Purpose: Defines the inactivity period after which a user session will automatically expire, measured in seconds.
# Valid Values: Non-negative integer (seconds).
# Default: 3600 (1 hour).
# Environment Variable Override: SESSION_TIMEOUT.

# ============================================================================
# CACHE CONFIGURATION
# ============================================================================

CACHE_TTL = int(os.getenv("CACHE_TTL", "300"))
# Purpose: Determines the Time-To-Live (in seconds) for cached data entries before they expire.
# Valid Values: Non-negative integer (seconds). 0 disables caching.
# Default: 300 (5 minutes).
# Environment Variable Override: CACHE_TTL.

# ============================================================================
# MONITORING & METRICS CONFIGURATION
# ============================================================================

ENABLE_METRICS = os.getenv("ENABLE_METRICS", "False").lower() == "true"
# Purpose: Toggles the collection and exposure of operational metrics for monitoring tools (e.g., Prometheus).
# Valid Values: True or False (boolean).
# Default: False.
# Environment Variable Override: ENABLE_METRICS.

METRICS_PORT = int(os.getenv("METRICS_PORT", "9090"))
# Purpose: Specifies the network port on which the metrics endpoint will be exposed if enabled.
# Valid Values: Valid TCP port number (e.g., 8080).
# Default: 9090.
# Environment Variable Override: METRICS_PORT.