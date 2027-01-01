import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../app/providers.dart';
import '../../data/market/market.dart' show marketCategoriesProvider;
import '../../data/market/market_v2.dart' show ShopPage, jsonMap;
import '../../data/market/market_v2_api.dart' show shopPageProvider;
import '../../data/market/trust.dart' show pendingReviewsProvider;
import '../../data/network/features.dart' show shopAccess;
import '../../data/network/network_access.dart';
import '../../data/network/seller_home.dart';
import '../../data/seller/home.dart';
import '../hire/hire_page.dart' show errorText;
import '../market_trust/trust_views.dart';
import '../market_v2/mv_ui.dart';
import '../market_v2/shop_page_screen.dart';
import 'pay_screen.dart' show pickShot;
import 'plans_page.dart';
import 'seller_go.dart' show goTo;
import 'seller_ui.dart';
import 'settings_page.dart';

/// My shop (`PhoneShop`): the card creators see, what is left to do, and the doors to the
/// reviews, the plan, the settings and the Workstation.
class ShopScreen extends ConsumerStatefulWidget {
  const ShopScreen({this.part, super.key});

  /// Opens this part of the page for change at once.
  final String? part;

  @override
  ConsumerState<ShopScreen> createState() => _ShopScreenState();
}

class _ShopScreenState extends ConsumerState<ShopScreen> {
  late String? _asked = widget.part;
  bool _all = false;
  bool _busy = false;
  Object? _error;

  bool get _may {
    final profile = ref.read(authControllerProvider).profile;
    return (profile?.can('market.manage') ?? false) ||
        (profile?.can('settings.manage') ?? false);
  }

  void _again() => ref
    ..invalidate(shopProfileProvider)
    ..invalidate(shopPageProvider(null))
    ..invalidate(sellerFirstProvider);

  Future<void> _edit(String part, Json shown) async {
    final saved = await openSeller<bool>(
      context,
      _EditPart(part: part, shown: shown),
    );
    if ((saved ?? false) && mounted) _again();
  }

  Future<void> _tick() async {
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await ref.read(networkRepositoryProvider).submitVerification();
      if (!mounted) return;
      mvToast(context, context.mv('s.shop.asked'));
      ref.invalidate(networkAccessProvider);
      _again();
    } on Object catch (error) {
      if (mounted) setState(() => _error = error);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final answer = ref.watch(shopProfileProvider);
    final shown = answer.valueOrNull;
    final shop = ref.watch(shopPageProvider(null)).valueOrNull;
    final asked = _asked;
    if (shown != null && asked != null) {
      _asked = null;
      if (asked != 'tick' && _may) {
        WidgetsBinding.instance.addPostFrameCallback((_) {
          if (mounted) unawaited(_edit(asked, shown));
        });
      }
    }
    void open(Widget page) => unawaited(openSeller<void>(context, page));
    final profile = ref.watch(authControllerProvider).profile;
    final waiting = shopAccess(profile).deals
        ? ref.watch(pendingReviewsProvider).valueOrNull?.items.length ?? 0
        : 0;
    return SellerPage(
      key: const ValueKey<String>('my-shop'),
      title: context.mv('s.shop.title'),
      onRefresh: () async {
        _again();
        await ref.read(shopProfileProvider.future);
      },
      children: <Widget>[
        if (shown == null && answer.hasError)
          MvError(
            answer.error!,
            onRetry: () => ref.invalidate(shopProfileProvider),
          )
        else if (shown == null) ...const <Widget>[
          MvWait(height: 230),
          MvWait(height: 180),
        ] else ...<Widget>[
          _Card(
            shown: shown,
            shop: shop,
            onCover: _may ? () => unawaited(_edit('cover', shown)) : null,
            onLogo: _may ? () => unawaited(_edit('who', shown)) : null,
          ),
          _parts(context, shown),
        ],
        if (_error != null) SlNote(errorText(_error!), tone: SlNoteTone.bad),
        SlCard(
          children: <Widget>[
            SlRows(
              children: <Widget>[
                if (shopAccess(profile).deals)
                  SlLine(
                    key: const ValueKey<String>('door-reviews'),
                    title: context.mv('s.shop.reviews'),
                    sub: shop?.rating == null
                        ? context.mv('s.shop.noReviews')
                        : context.mv('s.shop.reviewsN', <String, Object?>{
                            'rating': context.digits(shop!.rating!),
                            'n': context.digits(shop.reviews),
                          }),
                    action: waiting > 0
                        ? SlPill(context.digits(waiting), tone: SlPillTone.wait)
                        : null,
                    onTap: () => open(const SellerTrustScreen()),
                  ),
                SlLine(
                  key: const ValueKey<String>('door-plan'),
                  title: context.mv('s.shop.plan'),
                  sub: context.mv('s.shop.planHint'),
                  onTap: () => open(const PlansPage()),
                ),
                SlLine(
                  key: const ValueKey<String>('door-settings'),
                  title: context.mv('s.shop.settings'),
                  sub: context.mv('s.shop.settingsHint'),
                  onTap: () => open(const SellerSettingsPage()),
                ),
                SlLine(
                  key: const ValueKey<String>('door-workstation'),
                  title: context.mv('s.shop.workstation'),
                  sub: context.mv('s.shop.workstationHint'),
                  onTap: () => goTo(context, ref, 'workstation'),
                ),
              ],
            ),
          ],
        ),
        SlButton(
          context.mv('s.shop.open'),
          key: const ValueKey<String>('shop-preview'),
          big: true,
          onPressed: () => open(const ShopPageScreen()),
        ),
      ],
    );
  }

  String _hint(BuildContext context, ShopRow row, Json shown, ShopSetup setup) {
    String? text(String key) {
      final value = shown[key] as String?;
      return value == null || value.trim().isEmpty ? null : value.trim();
    }

    switch (row.part) {
      case 'tick':
        final day = setup.decidedAt;
        return row.done
            ? day == null
                  ? context.mv('s.shop.tickHave')
                  : context.mv('s.shop.tickDone', <String, Object?>{
                      'day': context.shortDate(day),
                    })
            : context.mv(
                row.waiting
                    ? 's.shop.tickWaiting'
                    : row.locked
                    ? 's.shop.tickLocked'
                    : 's.shop.tickAsk',
              );
      case 'who':
        return !row.done && row.missing.length < 3
            ? context.mv('s.shop.missing', <String, Object?>{
                'what': row.missing
                    .map((key) => context.mv('s.set.short.$key'))
                    .join(', '),
              })
            : context.niche(text('shop_category') ?? '');
      case 'phone':
        return context.mv(row.done ? 's.shop.phoneSet' : 's.shop.phoneHint');
      case 'page':
        return (text('facebook_page') ??
                text('website') ??
                context.mv('s.shop.oneOf'))
            .replaceFirst(RegExp(r'^https?://(www\.)?'), '');
      case 'city':
        return text('city') ?? '';
      case 'cover':
        return context.mv('s.shop.coverHint');
      default:
        return (context.bangla ? text('about_bn') : text('about_en')) ??
            text('about_bn') ??
            text('about_en') ??
            context.mv('s.shop.aboutHint');
    }
  }

  /// What is left first; everything that is done is one line until it is asked for.
  Widget _parts(BuildContext context, Json shown) {
    final setup = ShopSetup.fromJson(jsonMap(shown['setup']));
    // A server that does not count the page yet.
    if (setup.steps.isEmpty) {
      return SlCard(
        children: <Widget>[
          SlRows(
            children: <Widget>[
              for (final part in const <String>[
                'who',
                'phone',
                'page',
                'cover',
                'about',
                'city',
              ])
                SlLine(
                  title: context.mv('s.shop.$part'),
                  onTap: _may ? () => unawaited(_edit(part, shown)) : null,
                ),
            ],
          ),
        ],
      );
    }
    final rows = shopRows(setup);
    final left = rows.where((row) => !row.done).toList();
    final done = rows.where((row) => row.done).toList();
    Widget line(ShopRow row) => SlLine(
      key: ValueKey<String>('shop-part-${row.part}'),
      lead: DoneMark(done: row.done),
      title: context.mv('s.shop.${row.part}'),
      sub: _hint(context, row, shown, setup),
      action: !_may
          ? null
          : row.part == 'tick'
          ? row.done || row.locked
                ? null
                : SlButton.main(
                    context.mv('s.shop.ask'),
                    key: const ValueKey<String>('ask-tick'),
                    busy: _busy,
                    onPressed: () => unawaited(_tick()),
                  )
          : SlButton(
              context.mv(
                row.done
                    ? 's.shop.edit'
                    : row.part == 'about'
                    ? 's.shop.write'
                    : 's.shop.add',
              ),
              onPressed: () => unawaited(_edit(row.part, shown)),
            ),
    );
    return SlCard(
      key: const ValueKey<String>('shop-parts'),
      children: <Widget>[
        Row(
          spacing: 12,
          children: <Widget>[
            SlRing(setup.score),
            Expanded(
              child: Text(
                left.isEmpty
                    ? context.mv('s.shop.ready')
                    : context.mv('s.shop.left', <String, Object?>{
                        'n': context.digits(left.length),
                      }),
                style: slTitle,
              ),
            ),
          ],
        ),
        if (setup.reason case final String reason when reason.isNotEmpty)
          SlNote(
            '${context.mv('s.set.change')} $reason',
            tone: SlNoteTone.wait,
          ),
        if (!_may) Text(context.mv('s.shop.noChange'), style: slHint),
        SlRows(
          children: <Widget>[
            ...left.map(line),
            if (done.isNotEmpty)
              SlLine(
                key: const ValueKey<String>('shop-done'),
                lead: const DoneMark(done: true),
                title: done
                    .map((row) => context.mv('s.shop.${row.part}'))
                    .join(', '),
                sub: context.mv('s.shop.fine'),
                action: Icon(
                  _all ? Icons.expand_less_rounded : Icons.expand_more_rounded,
                  color: slSoft,
                ),
                onTap: () => setState(() => _all = !_all),
              ),
            if (_all) ...done.map(line),
          ],
        ),
      ],
    );
  }
}

/// The shop as creators see it: cover, logo, name, stars.
class _Card extends StatelessWidget {
  const _Card({
    required this.shown,
    required this.shop,
    required this.onCover,
    required this.onLogo,
  });

  final Json shown;
  final ShopPage? shop;
  final VoidCallback? onCover;
  final VoidCallback? onLogo;

  @override
  Widget build(BuildContext context) {
    final cover = shown['cover_url'] as String? ?? shop?.coverUrl;
    final logo = shown['logo_url'] as String? ?? shop?.logoUrl;
    final name = shown['public_name'] as String? ?? shop?.name ?? '';
    final category = shown['shop_category'] as String?;
    final verified = jsonMap(shown['setup'])['status'] == 'APPROVED';
    final rating = shop?.rating;
    final said = <String>[
      if (rating != null)
        context.mv('s.shop.reviewsN', <String, Object?>{
          'rating': context.digits(rating),
          'n': context.digits(shop!.reviews),
        }),
      if (shop?.paysOnTime ?? false) context.mv('mv.paysOnTime'),
    ].join(', ');
    return Material(
      color: Colors.white,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(16),
        side: const BorderSide(color: slLine),
      ),
      clipBehavior: Clip.antiAlias,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          AspectRatio(
            aspectRatio: 16 / 6,
            child: Stack(
              fit: StackFit.expand,
              children: <Widget>[
                if (cover == null)
                  const ColoredBox(color: slTint)
                else
                  MvPhoto(name: name, url: cover, niche: category),
                if (onCover != null)
                  Align(
                    alignment: cover == null
                        ? Alignment.center
                        : AlignmentDirectional.bottomEnd,
                    child: Padding(
                      padding: const EdgeInsets.all(8),
                      child: SlButton(
                        context.mv(
                          cover == null ? 's.shop.coverAdd' : 's.shop.edit',
                        ),
                        key: const ValueKey<String>('shop-cover'),
                        onPressed: onCover,
                      ),
                    ),
                  ),
              ],
            ),
          ),
          Padding(
            padding: const EdgeInsets.all(14),
            child: Row(
              spacing: 12,
              children: <Widget>[
                Semantics(
                  button: onLogo != null,
                  label: context.mv('s.shop.logo'),
                  child: InkWell(
                    onTap: onLogo,
                    child: SlPicture(name: name, url: logo, size: 56),
                  ),
                ),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    spacing: 3,
                    children: <Widget>[
                      Text(name, style: slTitle),
                      if (verified)
                        SlPill(
                          context.mv('net.v.VERIFIED'),
                          tone: SlPillTone.good,
                        ),
                      if (said.isNotEmpty) Text(said, style: slHint),
                    ],
                  ),
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }
}

/// One line of the shop page, open for change: only its own fields are sent.
class _EditPart extends ConsumerStatefulWidget {
  const _EditPart({required this.part, required this.shown});

  final String part;
  final Json shown;

  @override
  ConsumerState<_EditPart> createState() => _EditPartState();
}

class _EditPartState extends ConsumerState<_EditPart> {
  final Map<String, TextEditingController> _text =
      <String, TextEditingController>{};
  String? _category;
  bool _busy = false;
  bool _pictured = false;
  Object? _error;

  /// The new logo or cover, as it was picked.
  Uint8List? _photo;

  @override
  void dispose() {
    for (final controller in _text.values) {
      controller.dispose();
    }
    super.dispose();
  }

  String _was(String key) => widget.shown[key] as String? ?? '';

  TextEditingController _c(String key) => _text.putIfAbsent(
    key,
    // The number is stored encrypted and never sent back: its field starts empty.
    () =>
        TextEditingController(text: key == 'whatsapp_number' ? '' : _was(key)),
  );

  Future<bool> _run(
    Future<void> Function(SellerNetworkRepository shop) work,
  ) async {
    setState(() {
      _busy = true;
      _error = null;
    });
    var done = false;
    try {
      await work(ref.read(sellerNetworkRepositoryProvider));
      done = true;
      if (mounted) mvToast(context, context.mv('s.shop.saved'));
    } on Object catch (error) {
      if (mounted) setState(() => _error = error);
    }
    if (mounted) setState(() => _busy = false);
    return done;
  }

  Future<void> _picture(String kind) async {
    final photo = await pickShot(ref, wide: kind == 'cover');
    if (photo == null || !mounted) return;
    final done = await _run((shop) => shop.savePicture(kind, photo));
    if (!done || !mounted) return;
    if (kind == 'cover') return Navigator.of(context).pop(true);
    setState(() {
      _photo = photo;
      _pictured = true;
    });
  }

  Future<void> _save() async {
    final changes = <String, dynamic>{
      for (final MapEntry(:key, :value) in _text.entries)
        if (value.text.trim() != (key == 'whatsapp_number' ? '' : _was(key)))
          key: key == 'whatsapp_number' ? plain(value.text) : value.text.trim(),
      if (_category != null && _category != _was('shop_category'))
        'shop_category': _category,
    };
    if (changes.isEmpty) return Navigator.of(context).pop(_pictured);
    final done = await _run((shop) => shop.saveShopProfile(changes));
    if (done && mounted) Navigator.of(context).pop(true);
  }

  Widget _field(
    String key,
    String name, {
    String? hint,
    String? example,
    int lines = 1,
    int max = 200,
    TextInputType keyboard = TextInputType.text,
  }) => SlField(
    key: ValueKey<String>('shop-$key'),
    controller: _c(key),
    name: context.mv(name),
    hint: hint,
    example: example,
    lines: lines,
    maxLength: max,
    keyboard: keyboard,
  );

  @override
  Widget build(BuildContext context) => PopScope<bool>(
    canPop: !_pictured,
    onPopInvokedWithResult: (popped, _) {
      // A new logo is saved already: the page behind has to read again.
      if (!popped) Navigator.of(context).pop(true);
    },
    child: SellerPage(
      key: ValueKey<String>('shop-edit-${widget.part}'),
      title: context.mv('s.shop.${widget.part}'),
      foot: widget.part == 'cover'
          ? null
          : SlButton.main(
              context.mv('s.shop.save'),
              key: const ValueKey<String>('shop-save'),
              big: true,
              busy: _busy,
              onPressed: () => unawaited(_save()),
            ),
      children: <Widget>[
        SlCard(children: _fields(context)),
        if (_error != null) SlNote(errorText(_error!), tone: SlNoteTone.bad),
      ],
    ),
  );

  List<Widget> _fields(BuildContext context) => switch (widget.part) {
    'cover' => <Widget>[
      if (widget.shown['cover_url'] case final String url)
        ClipRRect(
          borderRadius: BorderRadius.circular(12),
          child: AspectRatio(
            aspectRatio: 16 / 6,
            child: MvPhoto(name: _was('public_name'), url: url),
          ),
        ),
      Text(context.mv('s.shop.coverHint'), style: slHint),
      SlButton.main(
        context.mv('s.shop.pickCover'),
        key: const ValueKey<String>('pick-cover'),
        big: true,
        busy: _busy,
        onPressed: () => unawaited(_picture('cover')),
      ),
    ],
    'who' => <Widget>[
      Row(
        spacing: 12,
        children: <Widget>[
          if (_photo case final Uint8List photo)
            ClipRRect(
              borderRadius: BorderRadius.circular(12),
              child: Image.memory(
                photo,
                width: 72,
                height: 72,
                cacheWidth: 216,
                fit: BoxFit.cover,
              ),
            )
          else
            SlPicture(
              name: _was('public_name'),
              url: widget.shown['logo_url'] as String?,
              size: 72,
            ),
          Flexible(
            child: SlButton(
              context.mv('s.shop.pickLogo'),
              key: const ValueKey<String>('pick-logo'),
              onPressed: _busy ? null : () => unawaited(_picture('logo')),
            ),
          ),
        ],
      ),
      _field('public_name', 's.shop.name', max: 120),
      _kinds(context),
    ],
    'about' => <Widget>[
      Text(context.mv('s.shop.aboutHint'), style: slHint),
      _field('about_bn', 's.shop.aboutBn', lines: 4, max: 1000),
      _field('about_en', 's.shop.aboutEn', lines: 4, max: 1000),
    ],
    'phone' => <Widget>[
      _field(
        'whatsapp_number',
        's.shop.phone',
        hint: context.mv(
          widget.shown['whatsapp_set'] == true
              ? 's.shop.phoneSet'
              : 's.shop.phoneHint',
        ),
        example: '01XXXXXXXXX',
        max: 20,
        keyboard: TextInputType.phone,
      ),
    ],
    'page' => <Widget>[
      Text(context.mv('s.shop.oneOf'), style: slHint),
      _field(
        'facebook_page',
        's.shop.facebook',
        example: 'https://facebook.com/yourshop',
        keyboard: TextInputType.url,
      ),
      _field(
        'website',
        's.shop.website',
        example: 'https://',
        keyboard: TextInputType.url,
      ),
    ],
    _ => <Widget>[_field('city', 's.shop.city', max: 80)],
  };

  /// The network's categories by name. What a shop typed before there was a list stays
  /// until it picks.
  Widget _kinds(BuildContext context) {
    final kinds = ref.watch(marketCategoriesProvider).valueOrNull ?? const [];
    final value = _category ?? _was('shop_category');
    final known = kinds
        .where(
          (kind) =>
              <String>[kind.slug, kind.nameEn, kind.nameBn].contains(value),
        )
        .firstOrNull;
    final slug = known?.slug ?? value;
    return SlSelect(
      name: context.mv('s.shop.category'),
      value: slug,
      items: <(String, String)>[
        ('', context.mv('s.shop.pickCategory')),
        if (slug.isNotEmpty && known == null) (slug, context.niche(slug)),
        for (final kind in kinds)
          (kind.slug, context.bangla ? kind.nameBn : kind.nameEn),
      ],
      onChanged: (next) => setState(() => _category = next),
    );
  }
}
