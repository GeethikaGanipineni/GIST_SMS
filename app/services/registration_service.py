"""Compatibility import for the approval service.

New code should import from :mod:`app.services.approval`.
"""

from app.services.approval import approve_registration

__all__ = ["approve_registration"]
