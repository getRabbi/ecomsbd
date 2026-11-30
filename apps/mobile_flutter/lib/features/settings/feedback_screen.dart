import 'dart:typed_data';

import 'package:dio/dio.dart';
import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:package_info_plus/package_info_plus.dart';

import '../../app/providers.dart';
import '../../core/api/api_error.dart';
import '../../l10n/app_locale.dart';
import '../../l10n/app_strings.dart';

const maxFeedbackText = 2000;
const minFeedbackText = 3;
const maxScreenshotBytes = 2 * 1024 * 1024;

/// A screenshot the seller picked: its name and bytes.
typedef PickedScreenshot = ({String name, Uint8List bytes});

/// Opens the system picker for one PNG or JPEG (injectable for tests).
Future<PickedScreenshot?> pickScreenshot() async {
  final picked = await FilePicker.pickFiles(
    type: FileType.custom,
    allowedExtensions: <String>['png', 'jpg', 'jpeg'],
    withData: true,
  );
  final file = picked?.files.singleOrNull;
  final bytes = file?.bytes;
  if (file == null || bytes == null) return null;
  return (name: file.name, bytes: bytes);
}

/// `3.1.0+314` from the installed app (injectable for tests).
Future<String> installedAppVersion() async {
  final info = await PackageInfo.fromPlatform();
  return '${info.version}+${info.buildNumber}';
}

/// `null` when the form may be sent, else the `fb.p.*` problem.
String? feedbackProblem(String text, PickedScreenshot? shot) {
  final length = text.trim().length;
  if (length < minFeedbackText) return 'TOO_SHORT';
  if (length > maxFeedbackText) return 'TOO_LONG';
  if (shot != null) {
    final bytes = shot.bytes;
    final png =
        bytes.length > 8 &&
        bytes[0] == 0x89 &&
        bytes[1] == 0x50 &&
        bytes[2] == 0x4E &&
        bytes[3] == 0x47;
    final jpeg =
        bytes.length > 3 &&
        bytes[0] == 0xFF &&
        bytes[1] == 0xD8 &&
        bytes[2] == 0xFF;
    if (!png && !jpeg) return 'NOT_AN_IMAGE';
    if (bytes.length > maxScreenshotBytes) return 'TOO_LARGE';
  }
  return null;
}

/// The form fields `POST /feedback` takes (the screenshot is added beside).
Map<String, String> feedbackFields({
  required String text,
  required String screen,
  required String appVersion,
  required String platform,
}) => <String, String>{
  'text': text.trim(),
  'screen': screen,
  'app_version': appVersion,
  'platform': platform,
};

/// "Feedback pathan" (launch run 19): any member sends the ecomsbd team a
/// note and an optional screenshot. The app version, the platform and the
/// [screen] it was opened from go with it.
class FeedbackScreen extends ConsumerStatefulWidget {
  const FeedbackScreen({
    super.key,
    required this.screen,
    this.pick = pickScreenshot,
    this.appVersion = installedAppVersion,
  });

  /// Where the seller was, e.g. `settings` or `orders`.
  final String screen;
  final Future<PickedScreenshot?> Function() pick;
  final Future<String> Function() appVersion;

  @override
  ConsumerState<FeedbackScreen> createState() => _FeedbackScreenState();
}

class _FeedbackScreenState extends ConsumerState<FeedbackScreen> {
  final _text = TextEditingController();
  PickedScreenshot? _shot;
  String? _problem;
  String? _reference;
  bool _busy = false;

  @override
  void dispose() {
    _text.dispose();
    super.dispose();
  }

  String _errorText(Object error) {
    final bn = context.strings.locale == AppLocale.bn;
    return error is ApiError
        ? (bn ? error.messageBn : error.messageEn)
        : context.tr('fb.failed');
  }

  Future<void> _attach() async {
    final shot = await widget.pick();
    if (shot != null && mounted) setState(() => _shot = shot);
  }

  Future<void> _send() async {
    final problem = feedbackProblem(_text.text, _shot);
    setState(() => _problem = problem);
    if (problem != null) return;
    setState(() => _busy = true);
    final messenger = ScaffoldMessenger.of(context);
    try {
      final platform = Theme.of(context).platform == TargetPlatform.iOS
          ? 'ios'
          : 'android';
      final fields = feedbackFields(
        text: _text.text,
        screen: widget.screen,
        appVersion: await widget.appVersion(),
        platform: platform,
      );
      final shot = _shot;
      final form = FormData.fromMap(<String, dynamic>{
        ...fields,
        if (shot != null)
          'screenshot': MultipartFile.fromBytes(
            shot.bytes,
            filename: shot.name,
          ),
      });
      final body = await ref
          .read(apiClientProvider)
          .post('/feedback', body: form);
      if (!mounted) return;
      setState(() {
        _reference = '${body['reference'] ?? ''}';
        _text.clear();
        _shot = null;
      });
    } catch (error) {
      if (mounted) {
        messenger.showSnackBar(SnackBar(content: Text(_errorText(error))));
      }
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final reference = _reference;
    final problem = _problem;
    return Scaffold(
      appBar: AppBar(title: Text(context.tr('fb.title'))),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          Text(context.tr('fb.subtitle')),
          const SizedBox(height: 12),
          if (reference != null)
            Card(
              key: const ValueKey('fb.sent'),
              child: Padding(
                padding: const EdgeInsets.all(12),
                child: Text(
                  context.tr('fb.sent', <String, Object?>{
                    'reference': reference,
                  }),
                ),
              ),
            ),
          TextField(
            key: const ValueKey('fb.text'),
            controller: _text,
            minLines: 5,
            maxLines: 10,
            maxLength: maxFeedbackText,
            enabled: !_busy,
            decoration: InputDecoration(
              labelText: context.tr('fb.label'),
              hintText: context.tr('fb.placeholder'),
              errorText: problem != null ? context.tr('fb.p.$problem') : null,
              border: const OutlineInputBorder(),
            ),
          ),
          const SizedBox(height: 8),
          OutlinedButton.icon(
            key: const ValueKey('fb.attach'),
            onPressed: _busy ? null : _attach,
            icon: const Icon(Icons.image_outlined),
            label: Text(
              _shot == null
                  ? context.tr('fb.screenshot')
                  : context.tr('fb.screenshotAdded', <String, Object?>{
                      'name': _shot!.name,
                    }),
            ),
          ),
          const SizedBox(height: 8),
          Text(context.tr('fb.attached')),
          const SizedBox(height: 12),
          FilledButton(
            key: const ValueKey('fb.send'),
            onPressed: _busy ? null : _send,
            child: Text(context.tr('fb.send')),
          ),
        ],
      ),
    );
  }
}
