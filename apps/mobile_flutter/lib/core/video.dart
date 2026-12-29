import 'dart:async';
import 'dart:io';
import 'dart:math' as math;

import 'package:dio/dio.dart';
import 'package:file_picker/file_picker.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

/// What the API takes as an intro video (the web's `INTRO_VIDEO`).
const int maxIntroBytes = 60000000;
const int maxIntroSeconds = 60;

/// The most of a video's index that is read; a minute of video has far less.
const int _maxIndex = 4000000;

/// Opens the system's own browser for one video, so the app needs no permission. The file
/// comes as a path: a video never fits in memory. Tests swap it.
class VideoPicker {
  const VideoPicker();

  /// `null`: nothing was picked.
  Future<String?> pick() async {
    // On an iPhone it is the Files browser, as for photos (`core/photo.dart`).
    final files = defaultTargetPlatform == TargetPlatform.iOS;
    final picked = await FilePicker.pickFiles(
      type: files ? FileType.custom : FileType.video,
      allowedExtensions: files ? const <String>['mp4', 'm4v'] : null,
    );
    return picked?.files.firstOrNull?.path;
  }

  /// Deletes the copy the picker made for the app.
  Future<void> forget() async {
    try {
      await FilePicker.clearTemporaryFiles();
    } on Object {
      // The phone clears it by itself, only later.
    }
  }
}

final videoPickerProvider = Provider<VideoPicker>((ref) => const VideoPicker());

/// Sends files to a signed link. Not the app's own client: the link is all the storage
/// needs, and the person's sign-in must not go there.
final storageDioProvider = Provider<Dio>((ref) => Dio());

enum VideoProblem { type, size, length, upload }

/// An MP4 on the phone, read in parts. What it is sent as has no `udta` and `meta` boxes,
/// where a phone writes the place it was filmed: each becomes an empty `free` box of the
/// same size, so nothing moves and the video plays as before (the web's `withoutPlace`).
class PhoneVideo {
  PhoneVideo._(this._file, this.size, this._at, this._index)
    : seconds = _seconds(_index),
      _codec = RegExp(
        'avc1|avc3|hvc1|hev1|av01|vp09|mp4v|dvh1',
      ).stringMatch(String.fromCharCodes(_index));

  final File _file;
  final int size;

  /// Where the index (`moov`) starts, and the index as it is sent.
  final int _at;
  final Uint8List _index;

  /// The length the file says it has.
  final double? seconds;
  final String? _codec;

  /// `null`: not an MP4 that can be read.
  static Future<PhoneVideo?> open(String path) async {
    final file = File(path);
    final reader = await file.open();
    try {
      final size = await reader.length();
      var at = 0;
      for (var i = 0; i < 32 && at + 8 <= size; i += 1) {
        await reader.setPosition(at);
        final head = await reader.read(16);
        if (head.length < 8) return null;
        final kind = _kind(head, 0);
        if (at == 0 && kind != 'ftyp') return null;
        final (length, before) = _length(head, 0, size - at);
        if (length < before) return null;
        if (kind == 'moov') {
          if (length > _maxIndex || at + length > size) return null;
          await reader.setPosition(at);
          final index = await reader.read(length);
          if (index.length != length) return null;
          _blank(index, before, length, film: true);
          return PhoneVideo._(file, size, at, index);
        }
        at += length;
      }
      return null;
    } finally {
      await reader.close();
    }
  }

  /// Why the API would refuse it, or `null`.
  VideoProblem? get problem {
    if (size > maxIntroBytes) return VideoProblem.size;
    if (_codec != 'avc1' && _codec != 'avc3') return VideoProblem.type;
    final length = seconds;
    return length != null && length > maxIntroSeconds + 0.5
        ? VideoProblem.length
        : null;
  }

  /// The file as it is sent: [size] bytes.
  Stream<List<int>> read() async* {
    yield* _file.openRead(0, _at);
    yield _index;
    yield* _file.openRead(_at + _index.length);
  }
}

String _kind(Uint8List bytes, int at) =>
    String.fromCharCodes(bytes, at + 4, at + 8);

/// A box's length, and how much of it comes before its content.
(int, int) _length(Uint8List bytes, int at, int rest) {
  final view = ByteData.sublistView(bytes, at);
  final size = view.getUint32(0);
  if (size == 1 && view.lengthInBytes >= 16) return (view.getUint64(8), 16);
  return (size == 0 ? rest : size, 8);
}

void _blank(Uint8List bytes, int from, int end, {required bool film}) {
  var at = from;
  while (at + 8 <= end) {
    final (size, head) = _length(bytes, at, end - at);
    if (size < head || size > end - at) return;
    final kind = _kind(bytes, at);
    if (kind == 'udta' || kind == 'meta') {
      bytes
        ..setAll(at + 4, 'free'.codeUnits)
        ..fillRange(at + head, at + size, 0);
    } else if (film && kind == 'trak') {
      _blank(bytes, at + head, at + size, film: false);
    }
    at += size;
  }
}

/// The length in the film's header (`mvhd`); `null` when it does not say.
double? _seconds(Uint8List index) {
  var at = _length(index, 0, index.length).$2;
  while (at + 8 <= index.length) {
    final (size, head) = _length(index, at, index.length - at);
    if (size < head || size > index.length - at) return null;
    if (_kind(index, at) == 'mvhd' && size >= head + 32) {
      final view = ByteData.sublistView(index, at + head, at + size);
      final long = view.getUint8(0) == 1;
      final scale = view.getUint32(long ? 20 : 12);
      final length = long ? view.getUint64(24) : view.getUint32(16);
      return scale == 0 ? null : length / scale;
    }
    at += size;
  }
  return null;
}

/// How much of the file went, in percent.
int sentPercent(int sent, int total) =>
    total <= 0 ? 0 : math.min(100, sent * 100 ~/ total);
