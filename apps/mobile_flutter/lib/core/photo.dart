import 'dart:ui' as ui;

import 'package:file_picker/file_picker.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:image/image.dart' as img;

/// The API takes a photo of at most 1 MB.
const int maxPhotoBytes = 1000000;

typedef PhotoPicker = Future<Uint8List?> Function();

/// Opens the system's photo browser; `null`: nothing was picked. Tests swap it.
///
/// On an iPhone it is the Files browser: ios/Podfile leaves the photo-library picker out
/// of the app, so that the app needs no photo permission.
final photoPickerProvider = Provider<PhotoPicker>(
  (ref) => () async {
    final files = defaultTargetPlatform == TargetPlatform.iOS;
    final picked = await FilePicker.pickFiles(
      type: files ? FileType.custom : FileType.image,
      allowedExtensions: files
          ? const <String>['jpg', 'jpeg', 'png', 'heic', 'webp']
          : null,
      withData: true,
    );
    return picked?.files.firstOrNull?.bytes;
  },
);

/// The photo as it is sent, or `null` when the phone cannot read it. Tests swap it.
final photoMakerProvider = Provider<Future<Uint8List?> Function(Uint8List)>(
  (ref) => redrawPhoto,
);

/// Always redrawn, so no place or camera data goes along, to fit [maxWidth] ×
/// [maxHeight] as a JPEG of at most 1 MB.
Future<Uint8List?> redrawPhoto(
  Uint8List bytes, {
  int maxWidth = 1080,
  int maxHeight = 1920,
}) async {
  try {
    final codec = await ui.instantiateImageCodecWithSize(
      await ui.ImmutableBuffer.fromUint8List(bytes),
      getTargetSize: (width, height) {
        final scale = <double>[
          1,
          maxWidth / width,
          maxHeight / height,
        ].reduce((a, b) => a < b ? a : b);
        return ui.TargetImageSize(
          width: (width * scale).round().clamp(1, maxWidth),
          height: (height * scale).round().clamp(1, maxHeight),
        );
      },
    );
    final image = (await codec.getNextFrame()).image;
    final raw = await image.toByteData();
    final size = (image.width, image.height);
    image.dispose();
    codec.dispose();
    if (raw == null) return null;
    return await compute(_encode, (raw.buffer.asUint8List(), size.$1, size.$2));
  } on Object {
    return null;
  }
}

Uint8List? _encode((Uint8List, int, int) photo) {
  final (rgba, width, height) = photo;
  // See-through parts would turn black in a JPEG. The colours come premultiplied, so
  // putting them on white is adding what is missing.
  for (var i = 0; i < rgba.length; i += 4) {
    final missing = 255 - rgba[i + 3];
    if (missing == 0) continue;
    for (var c = 0; c < 3; c += 1) {
      final value = rgba[i + c] + missing;
      rgba[i + c] = value > 255 ? 255 : value;
    }
  }
  final image = img.Image.fromBytes(
    width: width,
    height: height,
    bytes: rgba.buffer,
    numChannels: 4,
  ).convert(numChannels: 3);
  for (final quality in const <int>[85, 70, 55, 40]) {
    final jpeg = img.encodeJpg(image, quality: quality);
    if (jpeg.length <= maxPhotoBytes) return jpeg;
  }
  return null;
}
