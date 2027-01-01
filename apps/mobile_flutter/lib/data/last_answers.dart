import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../app/providers.dart';
import '../core/env.dart';
import 'auth/auth_models.dart';

/// What the API answered last on this person's Home (`POST /v1/app/last`, kept there for a
/// short time): on screen from the moment the app opens until the reads themselves answer.
///
/// It stands beside the providers, never in them: a form that reads one of them starts from
/// the real answer only, and a read that failed says so instead of showing an old number.

typedef _Json = Map<String, dynamic>;

/// The feed in the words the creator's Home asks it with.
Map<String, String> homeFeedQuery() => <String, String>{
  'surface': 'home',
  'platform': defaultTargetPlatform == TargetPlatform.iOS ? 'ios' : 'android',
};

/// Each in `PATHS` of the API's `last_answers.py`.
List<String> homeReads(WorkspaceKind kind) => switch (kind) {
  WorkspaceKind.seller => const <String>['/market/seller-home'],
  WorkspaceKind.creator => <String>[
    '/network/access',
    '/market/creator/profile',
    '/market/creator/counts',
    '/market/today',
    '/market/earnings/summary',
    '/market/contracts',
    '/market/reviews/count',
    '/market/trust',
    '/network/profile-views',
    '/opportunities',
    Uri(path: '/discovery/feed', queryParameters: homeFeedQuery()).toString(),
  ],
};

/// By path. Empty when nothing is kept, with an older server and when the call fails: then
/// the screen waits for its own reads, as before. One per workspace, asked again each time
/// Home opens without its answers: the server drops them at every change.
final _lastAnswersProvider = FutureProvider.autoDispose
    .family<Map<String, _Json>, ({String tenant, WorkspaceKind kind})>((
      ref,
      who,
    ) async {
      try {
        final kept = await ref
            .watch(apiClientProvider)
            .post(
              '/app/last',
              body: <String, dynamic>{
                'requests': <String>[
                  for (final read in homeReads(who.kind))
                    '${Env.apiVersionPrefix}$read',
                ],
              },
            );
        return <String, _Json>{
          for (final MapEntry(:key, :value) in kept.entries)
            if (value is _Json)
              Uri.parse(key).path.substring(Env.apiVersionPrefix.length): value,
        };
      } on Object {
        return const <String, _Json>{};
      }
    });

extension LastAnswer on WidgetRef {
  /// [fresh], or while its first answer is on its way the one the API kept of [path].
  AsyncValue<T> orLast<T>(
    AsyncValue<T> fresh,
    String path,
    T Function(Map<String, dynamic> json) parse,
  ) {
    if (fresh.hasValue || fresh.hasError) return fresh;
    final tenant = watch(authControllerProvider).profile?.activeTenant;
    if (tenant == null) return fresh;
    final kept = watch(
      _lastAnswersProvider((tenant: tenant.id, kind: tenant.kind)),
    ).valueOrNull?[path];
    if (kept == null) return fresh;
    try {
      return AsyncData<T>(parse(kept));
    } on Object {
      return fresh; // Kept by another version of the server.
    }
  }
}
