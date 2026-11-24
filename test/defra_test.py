# Copyright 2026 Democratized Data Foundation
#
# Use of this software is governed by the Business Source License
# included in the file licenses/BSL.txt.
#
# As of the Change Date specified in that file, in accordance with
# the Business Source License, use of this software will be governed
# by the Apache License, Version 2.0, included in the file
# licenses/APL.txt.

"""Smoke test: creates and closes an in-memory node."""

import sys

from defradb import DefraException, DefraNode, DefraNodeInitOptions

options = DefraNodeInitOptions()
options.in_memory = True
try:
    print("Creating DefraNode...")
    node = DefraNode(options)
    print("DefraNode created successfully.")
    node.close()
    print("DefraNode closed successfully.")
    print("Test passed.")
except DefraException as error:
    print("Test failed: %s" % error)
    sys.exit(1)
