# -*- coding: utf-8 -*-
# SPDX-FileCopyrightText: 2026 lols11
# SPDX-License-Identifier: MIT AND Beerware
"""ODIS Engineering / Jython 2.7: native UDS dump of compatible door ECUs.

Run as an ODIS macro with project VW46X already selected. No RAM loader,
Flash download, memory write, flash job or ECU reset is used.
See README_DUMP_UDS.md for usage.
"""
from __future__ import print_function

import binascii
import hashlib
import json
import os
import struct
import sys
import time

# ODIS logical diagnostic address, not CAN ID. Driver door = 0x42.
ECU_ADDRESS = 0x42
PROJECT = 'VW46X'
# None selects <java user.home>/Doors_dumps. A new run directory is always used.
OUTPUT_ROOT = None
IDENTITY_DIDS = (0xF187, 0xF191, 0xF189)
# Name, physical start, UDS start, size. DFlash is read first.
REGIONS = (('dflash', 0x4400, 0x000400, 4096),
           ('pflash', 0x28000, 0x828000, 98304))
BLOCK_SIZE = 256
try:
    TEXT_TYPE = unicode
except NameError:
    TEXT_TYPE = str


def console(message):
    """Flush each line so the ODIS console shows the last active operation."""
    print('[%s] %s' % (time.strftime('%H:%M:%S'), message))
    sys.stdout.flush()


class DumpError(Exception):
    pass


def octets(data):
    """Accept Python byte strings or Java signed byte arrays; reject text/objects."""
    if isinstance(data, bytearray):
        return [int(value) for value in data]
    if isinstance(data, bytes):
        return list(bytearray(data))
    if data is None or isinstance(data, TEXT_TYPE):
        raise DumpError('ODIS returned no response bytes')
    # Jython Java byte[] is iterable and its values can be negative.
    try:
        result = []
        for value in data:
            if not isinstance(value, (int,)):
                # Java boxed byte conversion, but never silently parse hex text.
                if isinstance(value, (str, bytes)):
                    raise ValueError('Text is not a Java byte array')
            number = int(value)
            if number < -128 or number > 255:
                raise ValueError('Byte outside signed/unsigned range')
            result.append(number & 255)
        if not result:
            raise ValueError('Empty byte array')
        return result
    except (TypeError, ValueError):
        raise DumpError('Unsupported ODIS response type: %s' % type(data))


def response_bytes(result):
    """Getter names seen in the local ODIS macro; validate before using data."""
    if result is None:
        raise DumpError('sendRawService returned None')
    for name in ('getResponse', 'getResponseData', 'getRawResponse', 'getRawData', 'getData'):
        method = getattr(result, name, None)
        if method is not None:
            value = method()
            if value is not None:
                try:
                    return octets(value)
                except DumpError:
                    continue
    return octets(result)


def hex_text(data):
    return ' '.join('%02X' % value for value in data)


def binary(data):
    return struct.pack('%dB' % len(data), *data)


def u32(data):
    if len(data) != 4:
        raise DumpError('Expected exactly four seed bytes')
    value = 0
    for byte in data:
        value = (value << 8) | byte
    return value


class Reader(object):
    def __init__(self, diagnostic, handle, log):
        self.diagnostic = diagnostic
        self.handle = handle
        self.log = log
        self.session_started = False
        self.last_request = time.time()
        self.last_exchange_seconds = 0.0

    def record(self, direction, payload):
        if self.log is not None:
            self.log.write(json.dumps({'time': time.time(), 'direction': direction,
                                       'uds': hex_text(payload)}) + '\n')
            self.log.flush()

    def request(self, payload, prefix):
        if payload[0] != 0x23:
            console('UDS TX %s - waiting for ECU response' % hex_text(payload))
        started = time.time()
        self.record('tx', payload)
        result = self.diagnostic.sendRawService(self.handle, hex_text(payload))
        response = response_bytes(result)
        if not response:
            raise DumpError('ODIS returned an empty response')
        self.last_exchange_seconds = max(0.0, time.time() - started)
        if payload[0] != 0x23:
            console('UDS RX SID=%02X, %d bytes, %.2f s' %
                    (response[0], len(response), self.last_exchange_seconds))
        self.record('rx', response)
        self.last_request = time.time()
        if response[0] == 0x7F:
            if len(response) != 3 or response[1] != payload[0]:
                raise DumpError('Malformed/unrelated negative response: ' + hex_text(response))
            if response[2] == 0x78:
                raise DumpError('ODIS exposed NRC78 without final response. Do not resend the request. '
                                'This API version needs a documented final-response wait method.')
            raise DumpError('SID %02X: NRC %02X' % (payload[0], response[2]))
        if response[:len(prefix)] != prefix:
            raise DumpError('Unexpected response %s to %s' % (hex_text(response), hex_text(payload)))
        return response

    def identify(self):
        identity = {}
        for did in IDENTITY_DIDS:
            code = [did >> 8, did & 255]
            response = self.request([0x22] + code, [0x62] + code)
            value = binary(response[3:]).rstrip(b'\x00 ').decode('ascii')
            identity['%04X' % did] = value
        return identity

    def authorize(self):
        # Raw requests avoid guessing ODX session names and securityAccess job parameters.
        self.session_started = True
        self.request([0x10, 0x60], [0x50, 0x60])
        response = self.request([0x27, 0x03], [0x67, 0x03])
        if len(response) != 6:
            raise DumpError('Application SecurityAccess requires a four-byte seed')
        seed = u32(response[2:])
        if seed != 0:  # UDS zero seed denotes an already authorized level.
            key = (seed + 0x1102) & 0xFFFFFFFF
            request = [0x27, 0x04] + list(bytearray(struct.pack('>I', key)))
            reply = self.request(request, [0x67, 0x04])
            if len(reply) != 2:
                raise DumpError('Unexpected SecurityAccess acknowledgement length')

    def keep_alive(self):
        # Every memory request also keeps the session active. No concurrent sender.
        if time.time() - self.last_request >= 1.0:
            response = self.request([0x3E, 0x00], [0x7E, 0x00])
            if len(response) != 2:
                raise DumpError('Unexpected TesterPresent response')

    def read(self, address, count):
        if not 1 <= count <= BLOCK_SIZE:
            raise DumpError('Invalid read length')
        if not any(start <= address and address + count <= start + size
                   for name, physical, start, size in REGIONS):
            raise DumpError('Read outside permitted native UDS ranges')
        if address >= 0x800000 and (address & 0x3FFF) + count > 0x4000:
            raise DumpError('Native reader must not cross a 16 KiB bank boundary')
        self.keep_alive()
        payload = [0x23, 0x23, (address >> 16) & 255, (address >> 8) & 255,
                   address & 255, count >> 8, count & 255]
        response = self.request(payload, [0x63])
        if len(response) != count + 1:
            raise DumpError('Read length mismatch at %06X: %d != %d' %
                            (address, len(response) - 1, count))
        return binary(response[1:])

    def finish(self):
        self.request([0x10, 0x01], [0x50, 0x01])
        self.session_started = False
        return self.identify()


def flush_file(stream):
    stream.flush()
    os.fsync(stream.fileno())


def save_manifest(directory, report):
    # Keep an incomplete manifest if replacing it fails (including on Windows).
    temporary = os.path.join(directory, 'manifest.json.partial')
    final = os.path.join(directory, 'manifest.json')
    with open(temporary, 'w') as stream:
        json.dump(report, stream, indent=2, sort_keys=True)
        flush_file(stream)
    if os.path.exists(final):
        os.remove(final)
    os.rename(temporary, final)


def dump_images(reader, directory, report):
    started = time.time()
    total = sum(region[3] for region in REGIONS)
    completed = 0
    for name, physical, start, size in REGIONS:
        console('READ %s: %d bytes, %d blocks; next UDS=%06X - waiting for ECU response' %
                (name, size, (size + BLOCK_SIZE - 1) // BLOCK_SIZE, start))
        final = os.path.join(directory, name + '.bin')
        if os.path.exists(final):
            raise DumpError('Refusing to overwrite an existing dump')
        digest = hashlib.sha256()
        with open(final, 'wb') as stream:
            for offset in range(0, size, BLOCK_SIZE):
                count = min(BLOCK_SIZE, size - offset, 0x4000 - ((start + offset) & 0x3FFF))
                data = reader.read(start + offset, count)
                stream.write(data)
                digest.update(data)
                stream.flush()
                completed += count
                done = offset + count
                elapsed = max(0.0, time.time() - started)
                eta = elapsed * (total - completed) / completed
                next_read = ('; next UDS=%06X' % (start + done)) if done < size else '; region read complete'
                console('PROGRESS %s: block %d/%d, %d/%d bytes (%.1f%%); '
                        'TOTAL %d/%d bytes (%.1f%%), elapsed %.1f s, ETA %.1f s, UDS %.2f s%s' %
                        (name, (offset // BLOCK_SIZE) + 1, (size + BLOCK_SIZE - 1) // BLOCK_SIZE,
                         done, size, 100.0 * done / size, completed, total,
                         100.0 * completed / total, elapsed, eta, reader.last_exchange_seconds, next_read))
            flush_file(stream)
        report['regions'][name] = {'physical_start': physical, 'uds_start': start,
                                   'size': size, 'reads': 1, 'sha256': digest.hexdigest()}
        save_manifest(directory, report)
        console('%s: %d bytes, SHA256 %s' % (name, size, digest.hexdigest()))


def new_run(parent, prefix='Doors'):
    if not os.path.isdir(parent):
        os.makedirs(parent)
    stem = time.strftime(prefix + '_%Y%m%d_%H%M%S')
    for index in range(1000):
        directory = os.path.join(parent, '%s_%03d' % (stem, index))
        try:
            os.mkdir(directory)  # Exclusive reservation before any diagnostic request.
            return directory
        except OSError:
            if not os.path.isdir(directory):
                raise
    raise DumpError('No free output directory')


def run(diagnostic, output_root):
    console('Free for all by lols11. MIT AND Beerware.')
    console('If you want to support me or check out my work, visit https://linktr.ee/lols11')
    directory = new_run(output_root)
    report = {'status': 'INCOMPLETE', 'project_expected': PROJECT, 'ecu_address': ECU_ADDRESS,
              'regions': {}, 'runtime': 'ODIS_ECU_NOT_PREVIOUSLY_VERIFIED',
              'gateway': 'GATEWAY_NOT_TESTED', 'method': 'native application UDS23; no loader'}
    save_manifest(directory, report)
    protocol_started = False
    primary_error = None
    console('Output: ' + directory)
    with open(os.path.join(directory, 'diagnostic.jsonl'), 'w') as log:
        try:
            console('Configuring ODIS diagnostic connection')
            diagnostic.configureSetting('Multilink.MaxNumberOfLogicalLinks', '1')
            # The API supplied has no verified project-selection method.
            # VW46X must be selected in the ODIS UI before running this macro.
            protocol_started = True
            console('Starting diagnostic protocol')
            diagnostic.startProtocol()
            console('Connecting to ECU %02X' % ECU_ADDRESS)
            connection = diagnostic.connectToEcu(ECU_ADDRESS)
            if connection is None:
                raise DumpError('connectToEcu returned None')
            handle = connection.getConnectionHandle()
            if handle is None:
                raise DumpError('ODIS returned no connection handle')
            console('Opening ECU connection')
            diagnostic.openConnection(handle)
            reader = Reader(diagnostic, handle, log)
            console('Reading ECU identification')
            report['identity'] = reader.identify()  # Record identity without comparing against the baseline.
            console('Entering session 10 60 and authorizing SecurityAccess 27 03/04')
            reader.authorize()
            console('SecurityAccess ready; starting memory dump')
            dump_images(reader, directory, report)
            report['status'] = 'DUMPS_READ_SESSION_RESTORE_PENDING'
            save_manifest(directory, report)
            console('Restoring default session and reading identification')
            report['identity_after_default_session'] = reader.finish()
            report['status'] = 'COMPLETE'
            save_manifest(directory, report)
        except BaseException as exc:
            console('ERROR: %s' % (str(exc) or type(exc).__name__))
            primary_error = exc
            report['status'] = 'INCOMPLETE'
            report['error'] = str(exc) or type(exc).__name__
            report['recovery'] = 'No automatic retry, reauthorization or ECU reset. Inspect log and ECU state.'
            save_manifest(directory, report)
            raise
        finally:
            if protocol_started:
                try:
                    console('Stopping diagnostic protocol')
                    diagnostic.stopProtocol()
                    console('Diagnostic protocol stopped')
                except BaseException as exc:
                    report['status'] = 'INCOMPLETE'
                    console('ERROR stopping protocol: %s' % str(exc))
                    report['stop_protocol_error'] = str(exc)
                    save_manifest(directory, report)
                    if primary_error is None:
                        raise
    console('COMPLETE: ' + directory)
    return directory


def main():
    from java.lang import System
    from de.volkswagen.odis.vaudas.vehiclefunction.automation import IDiagnosticInterface
    output = OUTPUT_ROOT or os.path.join(str(System.getProperty('user.home')), 'Doors_dumps')
    run(IDiagnosticInterface.Factory.getInstance(), output)


if __name__ == '__main__':
    main()
