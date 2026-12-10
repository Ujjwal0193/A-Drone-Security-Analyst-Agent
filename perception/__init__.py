"""Offline perception (plan §5.1-§5.7). Never imported by the deployed app.

Heavy libraries (torch, ultralytics, open-clip) are in the uv group `perception` and are
imported inside the functions that need them, so tests run without them.
"""
