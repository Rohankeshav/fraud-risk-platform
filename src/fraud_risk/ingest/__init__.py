"""Ingestion of transaction events.

Milestone 2 accepts one event, checks the tenant API key, and records the
event once. A retry with the same tenant and event id is acknowledged and
is not enqueued again.
"""
