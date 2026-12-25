import logging

import sentry_sdk
from sentry_sdk.integrations.argv import ArgvIntegration
from sentry_sdk.integrations.logging import LoggingIntegration


def init_sentry(dsn, **kwargs):
    off = {"mode": "off"}
    sentry_sdk.init(
        dsn=dsn,
        # requests, variables and source lines may contain passwords and the programs of users
        data_collection={
            "user_info": False,
            "cookies": off,
            "http_headers": {"request": off},
            "http_bodies": [],
            "url_query_params": off,
            "database_query_data": False,
            "queues": False,
            "stack_frame_variables": False,
            "frame_context_lines": 0,
        },
        max_request_body_size="never",
        max_breadcrumbs=0,
        auto_session_tracking=False,
        # The API catches all exceptions and logs them
        integrations=[LoggingIntegration(level=None, event_level=logging.ERROR, breadcrumb_level=None)],
        # manage.py inituser gets a password as an argument
        disabled_integrations=[ArgvIntegration],
        **kwargs)
