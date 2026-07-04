"""Service layer: UI-facing wrappers over the backend modules.

Pages import only from ``ui.services.*`` and ``ui.components.*`` — never directly
from ``agent`` / ``evaluation`` / ``review`` — so the backend can be swapped
(e.g. behind a future API) by touching this layer alone.
"""
