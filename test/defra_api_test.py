# Copyright 2026 Democratized Data Foundation
#
# Use of this software is governed by the Business Source License
# included in the file licenses/BSL.txt.
#
# As of the Change Date specified in that file, in accordance with
# the Business Source License, use of this software will be governed
# by the Apache License, Version 2.0, included in the file
# licenses/APL.txt.

"""Calls every public method of the SDK against real nodes, as the Java SDK's
DefraApiTest does. A method passes when it returns, or raises a
DefraException carrying DefraDB's message: the call crossed the C API and
reached DefraDB. Anything else (a missing function, a wrong struct field, a
crash) fails it. The core flows must also give the right results.

Run: python3 test/defra_api_test.py (with the SDK installed or on PYTHONPATH).
"""

import hashlib
import json
import logging
import os
import re
import secrets
import sys
import tempfile
import threading
import time
import warnings
from concurrent.futures import ThreadPoolExecutor

from defradb import (
    DefraBackupExportOptions,
    DefraBackupImportOptions,
    DefraCollectionOptions,
    DefraException,
    DefraNode,
    DefraNodeInitOptions,
    DefraPeerKeyring,
)

failures = []
passed = 0


def ok(name, call):
    """``call`` must return without raising."""
    global passed
    try:
        value = call()
        passed += 1
        return value
    except BaseException as error:  # noqa: B902 - a test records everything
        failures.append("%s: %r" % (name, error))
        return None


def reaches(name, call):
    """``call`` must reach DefraDB: return, or raise DefraDB's own error."""
    global passed
    try:
        call()
        passed += 1
    except DefraException as error:
        if not str(error):
            failures.append("%s: a DefraException with no message" % name)
        else:
            passed += 1
    except BaseException as error:
        failures.append("%s: %r" % (name, error))


def refuses(name, expected, call):
    """``call`` must raise a DefraException whose message contains ``expected``."""
    global passed
    try:
        call()
        failures.append('%s: expected a refusal containing "%s"' % (name, expected))
    except DefraException as error:
        if expected in str(error):
            passed += 1
        else:
            failures.append('%s: refused with "%s", expected "%s"' % (name, error, expected))
    except BaseException as error:
        failures.append("%s: %r" % (name, error))


def check(name, condition, detail):
    global passed
    if condition:
        passed += 1
    else:
        failures.append("%s: %s" % (name, detail))


def users():
    options = DefraCollectionOptions()
    options.name = "User"
    return options


def named(name):
    options = DefraCollectionOptions()
    options.name = name
    return options


def doc_id_of(added):
    match = re.search(r'"(bae-[0-9a-f-]+)"', added or "")
    return match.group(1) if match else ""


def contains(value, *parts):
    return value is not None and all(part in value for part in parts)


POLICY = "\n".join([
    "name: Test Policy",
    "resources:",
    "  - name: users",
    "    relations:",
    "      - name: reader",
    "      - name: editor",
    "    permissions:",
    "      - name: read",
    "        expr: reader",
    "      - name: update",
    "        expr: editor",
    "      - name: delete",
    "        expr: editor",
])


def in_memory(**fields):
    options = DefraNodeInitOptions()
    options.in_memory = True
    for key, value in fields.items():
        setattr(options, key, value)
    return options


def latch():
    event = threading.Event()
    return event, (lambda _value: event.set())


def main():
    node = ok("new DefraNode", lambda: DefraNode(in_memory(enable_development=True)))
    if node is None:
        report()

    # Version, node and identities.
    ok("get_version", lambda: node.get_version(False, False))
    ok("get_version full json", lambda: node.get_version(True, True))
    ok("get_node_options", node.get_node_options)
    ok("get_node_identity", node.get_node_identity)
    owner = ok("identity_new secp256k1", lambda: node.identity_new("secp256k1"))
    reader = ok("identity_new ed25519", lambda: node.identity_new("ed25519"))
    owner_key = ok("export_identity_private_key", lambda: node.export_identity_private_key(owner))
    imported = ok("identity_from_private_key", lambda: node.identity_from_private_key(owner_key))
    refuses("identity_from_private_key malformed", "", lambda: node.identity_from_private_key("not hex"))
    ok("free_identity", lambda: node.free_identity(imported))

    # Collections.
    ok("add_collection", lambda: node.add_collection("type User { name: String age: Int }"))
    described = ok("describe_collection", lambda: node.describe_collection(users()))
    check("describe_collection names User", contains(described, '"User"'), described)
    collection = ok("get_collection_by_name", lambda: node.get_collection_by_name("User"))
    ok("get_collection_by_name as identity", lambda: node.get_collection_by_name("User", owner))
    reaches("patch_collection", lambda: node.patch_collection("[]", ""))
    ok("add_collection Patched", lambda: node.add_collection("type Patched { a: Int }"))
    ok("patch_collection adds a field", lambda: node.patch_collection(
        '[{"op": "add", "path": "/Patched/Fields/-", "value": {"Name": "patchedField", "Kind": "String"}}]', ""))
    patched = ok("describe_collection after patch", lambda: node.describe_collection(named("Patched")))
    check("describe_collection shows the patched field", contains(patched, "patchedField"), patched)

    def set_active():
        version = users()
        version.version = collection.version_id()
        return node.set_active_collection(version)

    reaches("set_active_collection", set_active)

    # Documents, through the node and through a collection handle.
    added = ok("add_document", lambda: node.add_document('{"name":"Alice","age":30}', False, "", users()))
    doc_id = doc_id_of(added)
    check("add_document answers a DocID", doc_id.startswith("bae-"), added)
    got = ok("get_document", lambda: node.get_document(doc_id, False, users()))
    check("get_document returns Alice", contains(got, "Alice"), got)
    ok("update_document", lambda: node.update_document(doc_id, "", '{"age":31}', users()))
    updated = ok("get_document after update", lambda: node.get_document(doc_id, False, users()))
    check("update_document changes age", contains(updated, "31"), updated)
    bob_id = doc_id_of(ok("collection add_document", lambda: collection.add_document('{"name":"Bob"}', False, "")))
    ok("collection get_document", lambda: collection.get_document(bob_id, False))
    ok("collection update_document", lambda: collection.update_document(bob_id, "", '{"age":5}'))
    ok("collection delete_document", lambda: collection.delete_document(bob_id, ""))

    def add_signed():
        signed = users()
        signed.enable_signing = True
        return node.add_document('{"name":"Signed"}', False, "", signed)

    ok("add_document signed", add_signed)
    ok("add_document encrypted", lambda: node.add_document('{"name":"Secret"}', True, "", users()))

    # Queries and subscriptions.
    queried = ok("execute_query", lambda: node.execute_query("{ User { name } }", "", ""))
    check("execute_query sees Alice", contains(queried, "Alice"), queried)
    filtered = ok("execute_query with variables", lambda: node.execute_query(
        "query Q($n: String) { User(filter: {name: {_eq: $n}}) { name } }", "Q", '{"n":"Alice"}'))
    check("variables reach the query", contains(filtered, "Alice") and "Signed" not in filtered, filtered)
    picked = ok("execute_query picks the operation", lambda: node.execute_query(
        'query A { User(filter: {name: {_eq: "Alice"}}) { name } } '
        'query S { User(filter: {name: {_eq: "Signed"}}) { name } }', "S", ""))
    check("operation_name picks the operation", contains(picked, "Signed") and "Alice" not in picked, picked)
    lone = doc_id_of(ok("add_document with an unpaired surrogate",
                        lambda: node.add_document('{"name":"lone\ud800x"}', False, "", users())))
    lone_got = ok("get_document with an unpaired surrogate", lambda: node.get_document(lone, False, users()))
    check("an unpaired surrogate arrives as U+FFFD", contains(lone_got, "lone�x"), lone_got)
    paired = doc_id_of(ok("add_document with a surrogate pair",
                          lambda: node.add_document('{"name":"pair😀"}', False, "", users())))
    paired_got = ok("get_document with a surrogate pair", lambda: node.get_document(paired, False, users()))
    check("a surrogate pair arrives as its code point", contains(paired_got, "pair\U0001F600"), paired_got)
    event, on_event = latch()
    subscription = ok("subscribe", lambda: node.subscribe("subscription { User { name } }", on_event))
    ok("execute_query mutation", lambda: node.execute_query('mutation { add_User(input: {name: "Carol"}) { _docID } }', "", ""))
    check("subscription delivers an event", event.wait(10), "no event within 10s")
    ok("unsubscribe", lambda: node.unsubscribe(subscription))
    refuses("subscribe refuses a query", "not a subscription", lambda: node.subscribe("{ User { name } }", on_event))
    subscription_order(node)

    # Indexes.
    ok("new_index", lambda: node.new_index("by_name", "name", False, users()))
    indexes = ok("list_indexes", lambda: node.list_indexes(users()))
    check("list_indexes names by_name", contains(indexes, "by_name"), indexes)
    ok("delete_index", lambda: node.delete_index("by_name", users()))
    ok("collection new_index", lambda: collection.new_index("by_age", "age", False))
    ok("collection list_indexes", collection.list_indexes)
    ok("collection delete_index", lambda: collection.delete_index("by_age"))
    reaches("new_encrypted_index", lambda: node.new_encrypted_index("User", "name"))
    reaches("list_encrypted_indexes", lambda: node.list_encrypted_indexes("User"))
    reaches("delete_encrypted_index", lambda: node.delete_encrypted_index("User", "name"))
    reaches("collection new_encrypted_index", lambda: collection.new_encrypted_index("User", "age"))
    reaches("collection list_encrypted_indexes", lambda: collection.list_encrypted_indexes("User"))
    reaches("collection delete_encrypted_index", lambda: collection.delete_encrypted_index("User", "age"))

    # Transactions: writes are visible in the transaction, and outside it only
    # once it commits.
    txn = ok("transaction_create", lambda: node.transaction_create(False))
    ok("txn add_document", lambda: txn.add_document('{"name":"Dave"}', False, "", users()))
    inside = ok("txn execute_query", lambda: txn.execute_query("{ User { name } }", "", ""))
    outside = ok("execute_query beside txn", lambda: node.execute_query("{ User { name } }", "", ""))
    check("txn sees its write", contains(inside, "Dave"), inside)
    check("node does not see the uncommitted write", outside is not None and "Dave" not in outside, outside)
    ok("txn get_document", lambda: txn.get_document(doc_id, False, users()))
    ok("txn commit", txn.commit)
    committed = ok("execute_query after commit", lambda: node.execute_query("{ User { name } }", "", ""))
    check("commit makes the write visible", contains(committed, "Dave"), committed)
    check("Alice survives the commit", contains(committed, "Alice"), committed)

    # Every other transaction call, in a transaction that is discarded.
    ok("add_collection Scratch", lambda: node.add_collection("type Scratch { n: Int }"))
    ok("execute_query add Scratch", lambda: node.execute_query("mutation { add_Scratch(input: {n: 1}) { _docID } }", "", ""))
    other = ok("transaction_create for the rest", lambda: node.transaction_create(False))
    exercise_transaction(other, collection, doc_id, owner)
    ok("txn discard", other.discard)
    after_discard = ok("execute_query after discard", lambda: node.execute_query("{ User { name age } }", "", ""))
    check("a discarded transaction changes nothing",
          contains(after_discard, "Alice", "31") and "40" not in after_discard, after_discard)
    # Truncate is not transactional, in Go as in Rust: it applies at once.
    scratch = ok("execute_query Scratch", lambda: node.execute_query("{ Scratch { n } }", "", ""))
    check("a truncate through a transaction stands", contains(scratch, "[]"), scratch)

    read_only = ok("transaction_create read-only", lambda: node.transaction_create(True))
    ok("read-only txn execute_query", lambda: read_only.execute_query("{ User { name } }", "", ""))
    ok("read-only txn discard", read_only.discard)
    collection_txn = ok("transaction_create for collection", lambda: node.transaction_create(False))
    txn_collection = ok("txn get_collection_by_name", lambda: collection_txn.get_collection_by_name("User"))
    ok("txn collection add_document", lambda: txn_collection.add_document('{"name":"Erin"}', False, ""))
    ok("txn collection discard", collection_txn.discard)

    document_access_control(node, owner, reader)
    rust_additions(node, owner, collection)
    pinc_options()
    rest(node, doc_id)


def subscription_order(node):
    """One subscription's callbacks run in order and one at a time, a callback
    that raises is logged and loses only its own event, and nothing queued is
    delivered after unsubscribe or close."""
    ok("add_collection Ordered", lambda: node.add_collection("type Ordered { n: Int }"))
    count = 12
    seen, overlaps, logged = [], [], []
    running = threading.Lock()
    finished = threading.Event()

    class Log(logging.Handler):
        def emit(self, record):
            logged.append(record)

    def slow_first(value):
        if not running.acquire(blocking=False):
            overlaps.append(value)
            return
        try:
            n = int(re.search(r'"n":\s*(\d+)', value).group(1))
            # The earlier the event the slower its callback, so events handed
            # to several threads would finish out of order.
            time.sleep(0.005 * (count - n))
            seen.append(n)
            if n == count - 1:
                finished.set()
            if n == 3:
                raise ValueError("a failing callback")
        finally:
            running.release()

    def add(n):
        node.execute_query("mutation { add_Ordered(input: {n: %d}) { _docID } }" % n, "", "")

    log = Log()
    logger = logging.getLogger("defradb")
    logger.addHandler(log)
    logger.propagate = False
    try:
        subscription = node.subscribe("subscription { Ordered { n } }", slow_first)
        for n in range(count):
            add(n)
        check("every ordered event is delivered", finished.wait(10), seen)
        node.unsubscribe(subscription)
        check("callbacks run in order", seen == list(range(count)), seen)
        check("callbacks do not overlap", not overlaps, overlaps)
        check("a failing callback is logged", len(logged) == 1 and logged[0].exc_info is not None, logged)
    finally:
        logger.removeHandler(log)
        logger.propagate = True

    # The first callback holds the rest in the queue until after unsubscribe.
    started, release = threading.Event(), threading.Event()
    late = []

    def held(value):
        late.append(value)
        started.set()
        release.wait(10)

    subscription = node.subscribe("subscription { Ordered { n } }", held)
    for n in range(3):
        add(100 + n)
    check("the held callback starts", started.wait(10), late)
    time.sleep(0.2)
    node.unsubscribe(subscription)
    release.set()
    time.sleep(0.2)
    check("nothing is delivered after unsubscribe", len(late) == 1, late)

    # The same, until after the node closes.
    started.clear()
    release.clear()
    late.clear()
    closing = DefraNode(in_memory())
    closing.add_collection("type Ordered { n: Int }")
    closing.subscribe("subscription { Ordered { n } }", held)
    for n in range(3):
        closing.execute_query("mutation { add_Ordered(input: {n: %d}) { _docID } }" % n, "", "")
    check("the held callback starts before close", started.wait(10), late)
    time.sleep(0.2)
    ok("close with events queued", closing.close)
    release.set()
    time.sleep(0.2)
    check("nothing is delivered after close", len(late) == 1, late)


def exercise_transaction(txn, collection, doc_id, owner):
    ok("txn describe_collection", lambda: txn.describe_collection(users()))
    ok("txn get_collection_by_name", lambda: txn.get_collection_by_name("User"))
    ok("txn get_node_identity", txn.get_node_identity)
    ok("txn new_index", lambda: txn.new_index("txn_idx", "name", False, users()))
    ok("txn list_indexes", lambda: txn.list_indexes(users()))
    ok("txn delete_index", lambda: txn.delete_index("txn_idx", users()))
    ok("txn get_document", lambda: txn.get_document(doc_id, False, users()))
    ok("txn update_document", lambda: txn.update_document(doc_id, "", '{"age":40}', users()))
    reaches("txn list_lenses", txn.list_lenses)
    reaches("txn new_encrypted_index", lambda: txn.new_encrypted_index("User", "name"))
    reaches("txn list_encrypted_indexes", lambda: txn.list_encrypted_indexes("User"))
    reaches("txn delete_encrypted_index", lambda: txn.delete_encrypted_index("User", "name"))
    reaches("txn patch_collection", lambda: txn.patch_collection("[]", ""))

    def set_active():
        version = users()
        version.version = collection.version_id()
        return txn.set_active_collection(version)

    reaches("txn set_active_collection", set_active)
    ok("txn truncate_collection", lambda: txn.truncate_collection(named("Scratch")))
    reaches("txn refresh_view", lambda: txn.refresh_view(users()))
    reaches("txn add_view", lambda: txn.add_view("User { name }", "type TxnView { name: String }", ""))
    reaches("txn verify_block_signature", lambda: txn.verify_block_signature("secp256k1", "00", "bafy"))
    # DefraDB refuses these through a transaction handle.
    path = os.path.join(tempfile.gettempdir(), "txn.json")
    refuses("txn acp_add_dac_policy", "in a transaction", lambda: txn.acp_add_dac_policy(POLICY, owner))
    refuses("txn print_dump", "in a transaction", txn.print_dump)
    refuses("txn basic_export", "in a transaction", lambda: txn.basic_export(path))
    refuses("txn basic_import", "in a transaction", lambda: txn.basic_import(path))
    reaches("txn acp_disable_nac", lambda: txn.acp_disable_nac(owner))
    reaches("txn acp_re_enable_nac", lambda: txn.acp_re_enable_nac(owner))
    reaches("txn acp_get_nac_status", lambda: txn.acp_get_nac_status(owner))
    reaches("txn acp_add_nac_actor_relationship", lambda: txn.acp_add_nac_actor_relationship("admin", "did:key:z6MkTest", owner))
    reaches("txn acp_delete_nac_actor_relationship", lambda: txn.acp_delete_nac_actor_relationship("admin", "did:key:z6MkTest", owner))
    reaches("txn acp_add_dac_actor_relationship",
            lambda: txn.acp_add_dac_actor_relationship("User", doc_id, "reader", "did:key:z6MkTest", owner))
    reaches("txn acp_delete_dac_actor_relationship",
            lambda: txn.acp_delete_dac_actor_relationship("User", doc_id, "reader", "did:key:z6MkTest", owner))


def document_access_control(node, owner, reader):
    policy = ok("acp_add_dac_policy", lambda: node.acp_add_dac_policy(POLICY, owner))
    match = re.search(r'"PolicyID"\s*:\s*"([^"]+)"', policy or "")
    policy_id = match.group(1) if match else ""
    ok("add_collection with policy", lambda: node.add_collection(
        'type Secret @policy(id: "%s", resource: "users") { text: String }' % policy_id, owner))
    secret_id = doc_id_of(ok("add_document owned",
                             lambda: node.add_document('{"text":"hi"}', False, "", named("Secret"), owner)))

    def reader_did():
        with DefraNode(in_memory(identity=reader)) as reader_node:
            identity = reader_node.get_node_identity()
        return re.search(r'"DID"\s*:\s*"([^"]+)"', identity).group(1)

    reader_did = ok("reader DID", reader_did)
    hidden = ok("query as reader before grant", lambda: node.execute_query("{ Secret { text } }", "", "", reader))
    check("reader cannot see the secret", hidden is not None and "hi" not in hidden, hidden)
    ok("acp_add_dac_actor_relationship",
       lambda: node.acp_add_dac_actor_relationship("Secret", secret_id, "reader", reader_did, owner))
    shown = ok("query as reader after grant", lambda: node.execute_query("{ Secret { text } }", "", "", reader))
    check("reader sees the secret", contains(shown, "hi"), shown)
    ok("acp_delete_dac_actor_relationship",
       lambda: node.acp_delete_dac_actor_relationship("Secret", secret_id, "reader", reader_did, owner))
    ok("list_actions", lambda: node.list_actions(owner))

    # Node access control, on a node that has it.
    nac_node = ok("new DefraNode with NAC", lambda: DefraNode(in_memory(enable_node_acp=True, identity=owner)))
    if nac_node is not None:
        status = ok("acp_get_nac_status", lambda: nac_node.acp_get_nac_status(owner))
        check("NAC is enabled", contains(status, "enabled"), status)
        ok("acp_add_nac_actor_relationship", lambda: nac_node.acp_add_nac_actor_relationship("admin", reader_did, owner))
        ok("acp_delete_nac_actor_relationship", lambda: nac_node.acp_delete_nac_actor_relationship("admin", reader_did, owner))
        ok("acp_disable_nac", lambda: nac_node.acp_disable_nac(owner))
        ok("acp_re_enable_nac", lambda: nac_node.acp_re_enable_nac(owner))
        ok("close NAC node", nac_node.close)


# An age X25519 test key pair, the one defradb.rs's own FFI backup tests use.
AGE_RECIPIENT = "age1htyq3wktz602lkqacc0ewly7dcen4tpc36nk2xcc45sctlvka5wqtdmlcp"
AGE_SECRET = "AGE-SECRET-KEY-1XZ2YJ5E8HV8L9K5G3NVM7324DLJQUL8X943DZ4Y7EF0Q6L5AQFKQC5T5GX"


def export_options(**fields):
    options = DefraBackupExportOptions()
    for key, value in fields.items():
        setattr(options, key, value)
    return options


def import_options(**fields):
    options = DefraBackupImportOptions()
    for key, value in fields.items():
        setattr(options, key, value)
    return options


def write_file(path, text):
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def is_age_file(path):
    with open(path, "rb") as f:
        return f.read(len(b"age-encryption.org/")) == b"age-encryption.org/"


def backups(node):
    """CAR block backups: plain, encrypted to a recipient and with a
    passphrase, imported into fresh nodes, and an incremental one over an
    encrypted parent."""
    directory = tempfile.mkdtemp(prefix="defra")
    everything = os.path.join(directory, "all.car")
    # The node holds an encrypted User document, so a plain export of
    # everything needs its keys.
    refuses("basic_export without the keys of an encrypted document", "plaintext encryption keys", lambda: node.basic_export(everything))
    check(
        "a refused basic_export leaves no file",
        not os.path.exists(everything) and not os.path.exists(everything + ".temp"),
        "left " + everything,
    )
    ok("basic_export with keys", lambda: node.basic_export(everything, export_options(include_keys=True)))
    check("basic_export writes the file", os.path.exists(everything) and os.path.getsize(everything) > 0, "empty or missing " + everything)

    ok("add_collection for backups", lambda: node.add_collection("type Imported { name: String }"))
    ok("add_document for backups", lambda: node.add_document('{"name":"Zed"}', False, "", named("Imported")))

    plain = os.path.join(directory, "plain.car")
    ok("basic_export some collections", lambda: node.basic_export(plain, ["Imported"]))
    check("a plain backup is not an age file", not is_age_file(plain), "age header in " + plain)
    ok("basic_export some collections with options", lambda: node.basic_export(plain, export_options(collections=["Imported"])))
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        refuses("basic_export as JSON", "unsupported export format", lambda: node.basic_export(plain, ["Imported"], "json"))
    check("basic_export's format is deprecated", any(w.category is DeprecationWarning for w in caught), str([str(w.message) for w in caught]))

    identity_file = os.path.join(directory, "key.txt")
    write_file(identity_file, AGE_SECRET + "\n")
    passphrase_file = os.path.join(directory, "passphrase.txt")
    write_file(passphrase_file, "correct horse battery staple\n")
    wrong_passphrase_file = os.path.join(directory, "wrong.txt")
    write_file(wrong_passphrase_file, "not the passphrase\n")

    to_recipient = os.path.join(directory, "recipient.car")
    ok(
        "basic_export to a recipient",
        lambda: node.basic_export(to_recipient, export_options(collections=["Imported"], recipients=[AGE_RECIPIENT])),
    )
    check("a recipient's backup is an age file", is_age_file(to_recipient), "no age header in " + to_recipient)
    with_passphrase = os.path.join(directory, "passphrase.car")
    ok(
        "basic_export with a passphrase",
        lambda: node.basic_export(with_passphrase, export_options(collections=["Imported"], passphrase_file=passphrase_file)),
    )
    check("a passphrase backup is an age file", is_age_file(with_passphrase), "no age header in " + with_passphrase)

    refuses(
        "basic_export to a recipient and with a passphrase",
        "not both",
        lambda: node.basic_export(
            os.path.join(directory, "both.car"), export_options(recipients=[AGE_RECIPIENT], passphrase_file=passphrase_file)
        ),
    )
    refuses(
        "basic_export to an invalid recipient",
        "invalid age recipient",
        lambda: node.basic_export(os.path.join(directory, "bad.car"), export_options(recipients=["age1notarecipient"])),
    )

    # An incremental export whose parent is encrypted opens it with the
    # identity file.
    refuses(
        "basic_export over an encrypted parent without its key",
        "the backup is encrypted",
        lambda: node.basic_export(
            os.path.join(directory, "nokey.car"), export_options(collections=["Imported"], parents=[to_recipient])
        ),
    )
    ok(
        "basic_export over an encrypted parent",
        lambda: node.basic_export(
            os.path.join(directory, "incremental.car"),
            export_options(collections=["Imported"], parents=[to_recipient], identity_file=identity_file),
        ),
    )

    by_identity = import_options(identity_file=identity_file)
    restores("basic_import a plain backup", plain, None)
    restores("basic_import a recipient's backup", to_recipient, by_identity)
    restores("basic_import a passphrase backup", with_passphrase, import_options(passphrase_file=passphrase_file))
    restore_refused("basic_import an encrypted backup without a key", to_recipient, None, "the backup is encrypted")
    restore_refused(
        "basic_import with the wrong passphrase", with_passphrase, import_options(passphrase_file=wrong_passphrase_file), "passphrase"
    )
    restore_refused("basic_import a plain backup with a key", plain, by_identity, "not encrypted")


def restores(name, backup, options):
    """Imports ``backup`` into a fresh development node and finds its document."""
    fresh = ok(name + ": new node", lambda: DefraNode(in_memory(enable_development=True)))
    if fresh is None:
        return
    try:
        ok(name, lambda: fresh.basic_import(backup, options))
        rows = ok(name + ": query", lambda: fresh.execute_query("{ Imported { name } }", "", ""))
        check(name + " lands the document", contains(rows, "Zed"), rows)
    finally:
        fresh.close()


def restore_refused(name, backup, options, expected):
    fresh = ok(name + ": new node", lambda: DefraNode(in_memory(enable_development=True)))
    if fresh is None:
        return
    try:
        refuses(name, expected, lambda: fresh.basic_import(backup, options))
    finally:
        fresh.close()


def rest(node, doc_id):
    before_delete = ok("query before delete_document", lambda: node.get_document(doc_id, False, users()))
    check("Alice is there before the end", contains(before_delete, "Alice"), before_delete)

    backups(node)
    ok("print_dump", node.print_dump)
    reaches("verify_block_signature", lambda: node.verify_block_signature("secp256k1", "00", "bafy"))

    # Lenses and views.
    reaches("add_lens", lambda: node.add_lens('{"lenses": []}'))
    ok("list_lenses", node.list_lenses)
    reaches("set_lens", lambda: node.set_lens("a", "b", '{"lenses": []}'))
    ok("add_view", lambda: node.add_view("User { name }", "type UserView { name: String }", ""))
    reaches("refresh_view", lambda: node.refresh_view(named("UserView")))

    # Truncating and deleting collections.
    ok("add_collection to delete", lambda: node.add_collection("type Gone { x: Int }"))
    ok("truncate_collection", lambda: node.truncate_collection(named("Gone")))
    ok("delete_collection", lambda: node.delete_collection(["Gone"], False))
    ok("delete_document", lambda: node.delete_document(doc_id, "", users()))
    ok("get_document deleted", lambda: node.get_document(doc_id, True, users()))

    # Peer-to-peer: refused without P2P, working on a node with it.
    reaches("get_p2p_info without P2P", node.get_p2p_info)
    p2p = ok("new DefraNode with P2P",
             lambda: DefraNode(in_memory(disable_p2p=False, listening_addresses="127.0.0.1:0")))
    if p2p is not None:
        peer = "12D3KooWDpJ7As7BWAwRMfu1VU2WCqNjvq387JEYKDBj4kx6nXTN"
        peer_address = peer + "@127.0.0.1:1"
        ok("p2p add_collection", lambda: p2p.add_collection("type User { name: String }"))
        info = ok("get_p2p_info", p2p.get_p2p_info)
        ok("list_p2p_active_peers", p2p.list_p2p_active_peers)
        ok("add_p2p_collection", lambda: p2p.add_p2p_collection("User"))
        ok("list_p2p_collections", p2p.list_p2p_collections)
        reaches("delete_p2p_collection", lambda: p2p.delete_p2p_collection("User"))
        p2p_doc_id = doc_id_of(ok("p2p add_document", lambda: p2p.add_document('{"name":"P"}', False, "", users())))
        ok("add_p2p_document", lambda: p2p.add_p2p_document(p2p_doc_id))
        ok("list_p2p_documents", p2p.list_p2p_documents)
        reaches("delete_p2p_document", lambda: p2p.delete_p2p_document(p2p_doc_id))
        ok("list_p2p_replicators", p2p.list_p2p_replicators)
        reaches("connect_p2p_peers", lambda: p2p.connect_p2p_peers(peer_address))
        reaches("disconnect_p2p_peers", lambda: p2p.disconnect_p2p_peers(peer_address))
        reaches("add_p2p_replicator", lambda: p2p.add_p2p_replicator("User", info or ""))
        reaches("delete_p2p_replicator", lambda: p2p.delete_p2p_replicator("User", peer))
        version_id = lambda: p2p.get_collection_by_name("User").version_id()  # noqa: E731
        collection_id = lambda: p2p.get_collection_by_name("User").collection_id()  # noqa: E731
        reaches("sync_p2p_documents", lambda: p2p.sync_p2p_documents("User", p2p_doc_id, 1000))
        reaches("sync_p2p_documents as identity", lambda: p2p.sync_p2p_documents("User", p2p_doc_id, 1000, None))
        reaches("sync_p2p_collection_versions", lambda: p2p.sync_p2p_collection_versions(version_id(), 500))
        reaches("sync_p2p_branchable_collection", lambda: p2p.sync_p2p_branchable_collection(collection_id(), 60_000))
        reaches("sync_p2p_documents Go duration", lambda: p2p.sync_p2p_documents("User", p2p_doc_id, "1s"))
        reaches("sync_p2p_documents Go duration under a millisecond",
                lambda: p2p.sync_p2p_documents("User", p2p_doc_id, "500us"))
        reaches("sync_p2p_collection_versions Go duration", lambda: p2p.sync_p2p_collection_versions(version_id(), "1m30s"))
        reaches("sync_p2p_branchable_collection Go duration",
                lambda: p2p.sync_p2p_branchable_collection(collection_id(), "1.5h"))
        refuses("sync_p2p_documents bad timeout", "invalid timeout",
                lambda: p2p.sync_p2p_documents("User", p2p_doc_id, "soon"))

        def negative():
            try:
                p2p.sync_p2p_documents("User", p2p_doc_id, -1000)
            except ValueError:
                return None
            raise AssertionError("a negative timeout was accepted")

        ok("sync_p2p_documents negative timeout", negative)
        ok("close P2P node", p2p.close)

    ok("close", node.close)
    report()


def timed_sync(sync):
    """How long, in milliseconds, one document sync ran before it answered.
    DefraDB keeps trying an unanswered sync until its timeout, so this is about
    the timeout DefraDB was given. Fails if the sync still runs after 30s."""

    def run():
        start = time.monotonic()
        try:
            sync()
        except Exception:  # Expected: the sync gives up at its timeout.
            pass
        return int((time.monotonic() - start) * 1000)

    with ThreadPoolExecutor(1) as pool:
        return pool.submit(run).result(30)


# -----------------------------------------------------------------------------
# A P-256 identity for the remote signer, in pure Python: the standard library
# has no ECDSA, and the test needs no dependency for it.
# -----------------------------------------------------------------------------

P = 0xFFFFFFFF00000001000000000000000000000000FFFFFFFFFFFFFFFFFFFFFFFF
A = P - 3
N = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551
G = (0x6B17D1F2E12C4247F8BCE6E563A440F277037D812DEB33A0F4A13945D898C296,
     0x4FE342E2FE1A7F9B8EE7EB4A7C0F9E162BCE33576B315ECECBB6406837BF51F5)


def _add(p, q):
    if p is None:
        return q
    if q is None:
        return p
    if p[0] == q[0] and (p[1] + q[1]) % P == 0:
        return None
    if p == q:
        slope = (3 * p[0] * p[0] + A) * pow(2 * p[1], -1, P) % P
    else:
        slope = (q[1] - p[1]) * pow(q[0] - p[0], -1, P) % P
    x = (slope * slope - p[0] - q[0]) % P
    return x, (slope * (p[0] - x) - p[1]) % P


def _mul(k, point):
    out = None
    while k:
        if k & 1:
            out = _add(out, point)
        point = _add(point, point)
        k >>= 1
    return out


def _der_int(value):
    raw = value.to_bytes((value.bit_length() + 7) // 8 or 1, "big")
    if raw[0] & 0x80:
        raw = b"\0" + raw
    return b"\x02" + bytes([len(raw)]) + raw


def p256_sign(d, payload):
    """An ASN.1 DER ECDSA P-256 signature over SHA-256(payload)."""
    z = int.from_bytes(hashlib.sha256(payload).digest(), "big")
    while True:
        k = secrets.randbelow(N - 1) + 1
        r = _mul(k, G)[0] % N
        s = pow(k, -1, N) * (z + r * d) % N
        if r and s:
            body = _der_int(r) + _der_int(s)
            return b"\x30" + bytes([len(body)]) + body


BASE58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"


def base58(data):
    value = int.from_bytes(data, "big")
    out = ""
    while value:
        value, digit = divmod(value, 58)
        out = BASE58[digit] + out
    return "1" * (len(data) - len(data.lstrip(b"\0"))) + out


def p256_identity():
    """A P-256 private key, its compressed public key in hex, and its did:key."""
    d = secrets.randbelow(N - 1) + 1
    x, y = _mul(d, G)
    compressed = bytes([3 if y & 1 else 2]) + x.to_bytes(32, "big")
    # DefraDB's did:key for a P-256 key: the multicodec prefix 0x1200 as a
    # varint, then the uncompressed point (0x04 || X || Y).
    multicodec = b"\x80\x24\x04" + x.to_bytes(32, "big") + y.to_bytes(32, "big")
    return d, compressed.hex(), "did:key:z" + base58(multicodec)


def addresses(info):
    """The loopback pinc addresses (``<peer id>@127.0.0.1:<port>``) in
    get_p2p_info's JSON array."""
    return [a for a in json.loads(info or "[]") if "@127.0.0.1:" in a]


def rust_additions(node, owner, collection):
    """The calls the Rust C API added, which the Go-era SDK lacked."""
    # Identities.
    owner_did = ok("identity_did", lambda: node.identity_did(owner))
    check("identity_did is a did:key", owner_did is not None and owner_did.startswith("did:key:"), owner_did)
    reaches("identity_from_bearer_token", lambda: node.identity_from_bearer_token(owner_did, "token"))
    ok("set_node_identity", lambda: node.set_node_identity(owner))
    node_identity = ok("get_node_identity after set_node_identity", node.get_node_identity)
    check("the node takes the identity", contains(node_identity, str(owner_did)), node_identity)
    ok("set_node_identity None", lambda: node.set_node_identity(None))

    # A remote identity: DefraDB signs through the Python signer.
    d, public_hex, did = p256_identity()
    signatures = []

    def signer(signer_did, key_type, payload):
        signatures.append(signer_did)
        return p256_sign(d, payload)

    remote = ok("identity_remote", lambda: node.identity_remote(did, "secp256r1", public_hex, signer))
    ok("identity_remote again with the same signer", lambda: node.identity_remote(did, "secp256r1", public_hex, signer))
    refuses("identity_remote with a mismatched DID", "mismatch",
            lambda: node.identity_remote(owner_did, "secp256r1", public_hex, signer))
    refuses("identity_remote without a signer", "needs a signer",
            lambda: node.identity_remote(did, "secp256r1", public_hex, None))
    if remote is not None:
        signing = ok("new DefraNode with a remote identity", lambda: DefraNode(in_memory(identity=remote)))
        if signing is not None:
            ok("remote node add_collection", lambda: signing.add_collection("type Note { text: String }"))
            ok("remote node add_document", lambda: signing.add_document('{"text":"signed"}', False, "", named("Note")))
            check("the Python signer signs the node's blocks", len(signatures) > 0, "no signature requested")
            ok("close remote node", signing.close)

    # Saving many documents, and purging.
    ok("save_documents", lambda: node.save_documents('[{"name":"S1"},{"name":"S2"}]', False, "", users()))
    saved = ok("query saved", lambda: node.execute_query("{ User { name } }", "", ""))
    check("save_documents adds both", contains(saved, "S1", "S2"), saved)
    ok("collection save_documents", lambda: collection.save_documents('[{"name":"S3"}]', False, "", None))
    to_purge = doc_id_of(ok("add_document to purge", lambda: node.add_document('{"name":"Purged"}', False, "", users())))
    purged = ok("purge_documents", lambda: node.purge_documents([to_purge], users()))
    check("purge_documents counts one", purged is not None and '"Count":1' in purged.replace(" ", ""), purged)
    after_purge = ok("query after purge", lambda: node.execute_query("{ User { name } }", "", ""))
    check("the purged document is gone", after_purge is not None and "Purged" not in after_purge, after_purge)
    ok("collection purge_documents",
       lambda: collection.purge_documents(["bae-00000000-0000-0000-0000-000000000000"], None))

    # Asynchronous queries, on the node and in a transaction.
    answer = ok("execute_query_async", lambda: node.execute_query_async("{ User { name } }", "", "", None).result(10))
    check("execute_query_async answers", contains(answer, "S1"), answer)
    answer = ok("execute_query_async with variables", lambda: node.execute_query_async(
        "query Q($n: String) { User(filter: {name: {_eq: $n}}) { name } }", "Q", '{"n":"S2"}', None).result(10))
    check("execute_query_async passes variables", contains(answer, "S2") and "S1" not in answer, answer)

    def async_failure():
        future = node.execute_query_async("{ User { name } }", "", "not json", None)
        try:
            future.result(10)
        except DefraException as error:
            if str(error):
                return None
            raise
        raise AssertionError("malformed variables were accepted")

    ok("execute_query_async failure completes the future", async_failure)
    txn = ok("transaction_create for additions", lambda: node.transaction_create(False))
    ok("txn save_documents", lambda: txn.save_documents('[{"name":"T1"}]', False, "", users(), None))
    answer = ok("txn execute_query_async", lambda: txn.execute_query_async("{ User { name } }", "", "", None).result(10))
    check("txn execute_query_async sees its write", contains(answer, "T1"), answer)
    ok("txn purge_documents",
       lambda: txn.purge_documents(["bae-00000000-0000-0000-0000-000000000000"], users(), None))
    reaches("txn batch_start", lambda: txn.batch_start(None))
    reaches("txn batch_sign", lambda: txn.batch_sign(None))
    ok("txn discard additions", txn.discard)

    # Batch signing on the node.
    reaches("batch_start", lambda: node.batch_start(owner))
    reaches("add_document in a batch", lambda: node.add_document('{"name":"Batched"}', False, "", users(), owner))
    reaches("batch_sign", lambda: node.batch_sign(owner))

    # Node events.
    event, on_event = latch()
    events = ok("subscribe_events", lambda: node.subscribe_events("*", on_event, None))
    ok("write for an event", lambda: node.add_document('{"name":"Evented"}', False, "", users()))
    check("subscribe_events delivers an event", event.wait(10), "no event within 10s")
    ok("unsubscribe events", lambda: node.unsubscribe(events))

    # Profiling, absent from a default build.
    trace = os.path.join(tempfile.gettempdir(), "trace.json")
    refuses("profiling_start", "profiling", lambda: DefraNode.profiling_start(trace))
    refuses("profiling_stop", "profiling", DefraNode.profiling_stop)

    # Out of development mode, the development-only calls are refused.
    plain = ok("new DefraNode out of development mode", lambda: DefraNode(in_memory()))
    if plain is not None:
        path = os.path.join(tempfile.mkdtemp(), "plain.json")
        refuses("print_dump out of development mode", "development mode", plain.print_dump)
        refuses("basic_export out of development mode", "development mode", lambda: plain.basic_export(path))
        # A real file, so only the mode can refuse the import.
        with open(path, "w", encoding="utf-8") as f:
            f.write("{}")
        refuses("basic_import out of development mode", "development mode", lambda: plain.basic_import(path))
        ok("close plain node", plain.close)

    # A node whose node access control is owned by a DID it holds no key for.
    owned = ok("new DefraNode with a NAC owner", lambda: DefraNode(in_memory(node_acp_owner=owner_did)))
    if owned is not None:
        status = ok("acp_get_nac_status with a NAC owner", lambda: owned.acp_get_nac_status(owner))
        check("a NAC owner enables NAC", contains(status, "enabled"), status)
        ok("close NAC owner node", owned.close)

    # A node with no query time limit.
    untimed = ok("new DefraNode with no query timeout", lambda: DefraNode(in_memory(query_timeout_secs=-1)))
    if untimed is not None:
        ok("close untimed node", untimed.close)

    # Node access control purge.
    nac_node = ok("new DefraNode with NAC for purge", lambda: DefraNode(
        in_memory(enable_node_acp=True, identity=owner, enable_development=True)))
    if nac_node is not None:
        ok("acp_purge_nac", lambda: nac_node.acp_purge_nac(owner))
        ok("close NAC purge node", nac_node.close)

    # Replication through a filter, P2P extras and the mobile calls.
    asked = []

    def keep(collection_id, collection_name, doc_id, fields_json):
        asked.append(doc_id)
        return "skip" not in fields_json

    receiver = ok("new receiver with a replication filter", lambda: DefraNode(in_memory(
        disable_p2p=False, listening_addresses="127.0.0.1:0", replication_filter=keep)))
    sender = ok("new sender", lambda: DefraNode(in_memory(disable_p2p=False, listening_addresses="127.0.0.1:0")))
    if receiver is not None and sender is not None:
        items = named("Item")
        ok("receiver add_collection", lambda: receiver.add_collection("type Item { name: String }"))
        ok("sender add_collection", lambda: sender.add_collection("type Item { name: String }"))
        receiver_addresses = addresses(ok("receiver get_p2p_info", receiver.get_p2p_info))
        check("the receiver listens", len(receiver_addresses) > 0, "no address")
        ok("add_p2p_replicator to the receiver", lambda: sender.add_p2p_replicator("Item", ",".join(receiver_addresses)))
        ok("sender adds a kept document", lambda: sender.add_document('{"name":"keep"}', False, "", items))
        ok("sender adds a refused document", lambda: sender.add_document('{"name":"skip"}', False, "", items))
        received = ""
        for _ in range(100):
            if "keep" in received:
                break
            time.sleep(0.2)
            received = receiver.execute_query("{ Item { name } }", "", "")
        time.sleep(1)
        final = receiver.execute_query("{ Item { name } }", "", "")
        check("the filter keeps a matching document", "keep" in final, final)
        check("the filter refuses the other", "skip" not in final, final)
        check("the filter was asked", len(asked) > 0, "never asked")

        # A sync between connected peers ends by its timeout: a document the
        # receiver asks for that no peer answers runs until then, so a timeout
        # DefraDB did not get (0 is no limit) would hang here.
        ok("receiver add_collection Pulled", lambda: receiver.add_collection("type Pulled { name: String }"))
        ok("sender add_collection Pulled", lambda: sender.add_collection("type Pulled { name: String }"))
        sender_addresses = addresses(ok("sender get_p2p_info", sender.get_p2p_info))
        ok("sender add_p2p_collection Pulled", lambda: sender.add_p2p_collection("Pulled"))
        ok("receiver add_p2p_collection Pulled", lambda: receiver.add_p2p_collection("Pulled"))
        ok("receiver connects to the sender", lambda: receiver.connect_p2p_peers(",".join(sender_addresses)))
        unknown = "bae-00000000-0000-0000-0000-000000000000"
        two_seconds = ok("sync_p2p_documents with a 2s timeout",
                         lambda: timed_sync(lambda: receiver.sync_p2p_documents("Pulled", unknown, 2000)))
        check("a 2s sync ends near 2s", two_seconds is not None and 1_500 <= two_seconds < 10_000, "%sms" % two_seconds)
        under_one = ok("sync_p2p_documents with a 500us Go timeout",
                       lambda: timed_sync(lambda: receiver.sync_p2p_documents("Pulled", unknown, "500us")))
        check("a sub-millisecond sync is not unlimited", under_one is not None and under_one < 1_500, "%sms" % under_one)

        ok("retry_p2p_replicators", lambda: sender.retry_p2p_replicators(None))
        reaches("add_p2p_replicator filtered", lambda: sender.add_p2p_replicator(
            "Item", ",".join(receiver_addresses), '{"Item": {"name": {"_eq": "keep"}}}', None))
        reaches("get_shareable_address", lambda: sender.get_shareable_address(None))
        reaches("get_sync_status", lambda: sender.get_sync_status(None))
        reaches("notify_network_change", lambda: sender.notify_network_change(None))
        receiver_peer = receiver_addresses[0].split("@")[0] if receiver_addresses else ""
        reaches("get_peer_details", lambda: sender.get_peer_details(receiver_peer, None))
    if sender is not None:
        ok("close sender", sender.close)
    if receiver is not None:
        ok("close receiver", receiver.close)


class MemoryKeyring(DefraPeerKeyring):
    """A keyring in a dict, recording each call."""

    def __init__(self):
        self.keys = {}
        self.calls = []

    def get(self, name):
        self.calls.append(("get", name))
        return self.keys.get(name)

    def set(self, name, key):
        self.calls.append(("set", name))
        self.keys[name] = bytes(key)


def peer_id_of(node):
    """The peer ID in a node's first pinc address, once it listens."""
    for _ in range(50):
        found = addresses(node.get_p2p_info())
        if found:
            return found[0].split("@")[0]
        time.sleep(0.2)
    return None


def pinc_options():
    """The pinc fields of DefraNodeInitOptions, and the host peer keyring."""
    global passed
    options = DefraNodeInitOptions()
    for removed in ("p2p_transport", "iroh_relay_url", "disable_p2p_listen", "p2p_max_streams_per_peer"):
        try:
            setattr(options, removed, "x")
            failures.append("setting removed option %s: not refused" % removed)
        except AttributeError:
            passed += 1

    refuses("listening_addresses is one address",
            "one address",
            lambda: DefraNode(in_memory(disable_p2p=False, listening_addresses="127.0.0.1:0,127.0.0.1:0")))
    refuses("a multiaddr is not a pinc address",
            "listening address",
            lambda: DefraNode(in_memory(disable_p2p=False, listening_addresses="/ip4/127.0.0.1/udp/0")))
    allowed = ok("new DefraNode with pinc_allowed_peers", lambda: DefraNode(in_memory(
        disable_p2p=False, listening_addresses="127.0.0.1:0", pinc_allowed_peers="0000000000000000000000000000000000000000000000000000000000000000")))
    if allowed is not None:
        ok("close pinc_allowed_peers node", allowed.close)

    directory = tempfile.mkdtemp()
    path = os.path.join(directory, "node")
    keyring = MemoryKeyring()

    def keyring_node(ring):
        options = DefraNodeInitOptions()
        options.db_path = path
        options.disable_p2p = False
        options.listening_addresses = "127.0.0.1:0"
        options.peer_keyring = ring
        return DefraNode(options)

    first = ok("new DefraNode with a peer keyring", lambda: keyring_node(keyring))
    if first is None:
        return
    first_id = peer_id_of(first)
    ok("close keyring node", first.close)
    check("the node stores its peer key in the keyring", ("set", "peer-key") in keyring.calls, keyring.calls)
    check("the key is not empty", len(keyring.keys.get("peer-key", b"")) > 0, keyring.keys)

    again = ok("reopen with the keyring", lambda: keyring_node(keyring))
    if again is not None:
        check("the keyring keeps the peer ID", peer_id_of(again) == first_id and first_id is not None,
              "%s then %s" % (first_id, peer_id_of(again)))
        ok("close reopened keyring node", again.close)
    try:
        keyring_node(None).close()
        failures.append("a keyring store opened without its keyring")
    except DefraException:
        passed += 1

    class FailingKeyring(MemoryKeyring):
        def get(self, name):
            raise OSError("keystore locked")

    fresh = os.path.join(directory, "fresh")
    try:
        options = DefraNodeInitOptions()
        options.db_path = fresh
        options.disable_p2p = False
        options.listening_addresses = "127.0.0.1:0"
        options.peer_keyring = FailingKeyring()
        DefraNode(options).close()
        failures.append("a failing keyring did not stop the node")
    except DefraException:
        passed += 1


def report():
    for failure in failures:
        print("FAIL " + failure, file=sys.stderr)
    print("%d passed, %d failed" % (passed, len(failures)))
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(0 if not failures else 1)


if __name__ == "__main__":
    main()
