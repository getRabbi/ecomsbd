import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/api/api_error.dart';
import '../../core/money.dart';
import '../../data/market/discovery.dart';
import '../../data/market/market.dart';
import '../../design/components/states.dart';
import '../../design/components/surfaces.dart';
import '../../design/tokens.dart';
import '../../l10n/app_locale.dart';
import '../../l10n/app_strings.dart';
import '../../widgets/brand/ecoms_logo_loader.dart';
import 'studio_deals.dart';

final _feedCategoriesProvider =
    FutureProvider.autoDispose<List<MarketCategory>>((ref) {
      return ref.watch(marketRepositoryProvider).categories();
    });

String get _platform =>
    defaultTargetPlatform == TargetPlatform.iOS ? 'ios' : 'android';

/// Discovery signals from the phone (V5 §4.3): impressions, opens and
/// searches, sent every 15 s, at 20 events, when the app goes to the
/// background and when the feed closes. Counters only: a failed send is
/// dropped.
class DiscoveryEvents {
  DiscoveryEvents(DiscoveryRepository repository) : this.to(repository.events);

  /// The same batching to another route (V6 paid-work lists).
  DiscoveryEvents.to(this._post) {
    _timer = Timer.periodic(eventFlushEvery, (_) => flush());
  }

  final Future<void> Function(List<Map<String, dynamic>>) _post;
  final EventBatch _batch = EventBatch();
  final ImpressionLedger _ledger = ImpressionLedger();
  Timer? _timer;

  void track(Map<String, dynamic> event) {
    final full = _batch.add(<String, dynamic>{
      ...event,
      'id': eventId(),
      'platform': _platform,
    });
    if (full != null) _send(full);
  }

  /// A card seen (≥ 50% for ≥ 1 s): counted once per feed response.
  void impression(String listingId, FeedPosition where) {
    if (seenOnce(where.requestId, listingId)) {
      track(<String, dynamic>{
        'type': 'impression',
        'listing_id': listingId,
        ...where.toJson(),
      });
    }
  }

  /// `true` the first time [id] is seen in [list] (a feed response or a screen).
  bool seenOnce(String list, String id) => _ledger.seen(list, id);

  void flush() => _send(_batch.drain());

  void dispose() {
    _timer?.cancel();
    _timer = null;
    flush();
  }

  void _send(List<Map<String, dynamic>> events) {
    if (events.isEmpty) return;
    unawaited(_quietly(() => _post(events)));
  }
}

Future<void> _quietly(Future<void> Function() send) async {
  try {
    await send();
  } on Object {
    // A counter, not a record: the next batch carries on.
  }
}

/// Calls [onSeen] once, when at least half of [child] has stayed inside the
/// scrolling feed (or the screen) for a second. No package: the card measures
/// itself against its [Scrollable] whenever the feed scrolls.
class ImpressionProbe extends StatefulWidget {
  const ImpressionProbe({required this.onSeen, required this.child, super.key});

  final VoidCallback onSeen;
  final Widget child;

  @override
  State<ImpressionProbe> createState() => _ImpressionProbeState();
}

class _ImpressionProbeState extends State<ImpressionProbe> {
  ScrollPosition? _position;
  Timer? _timer;
  bool _done = false;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    final position = Scrollable.maybeOf(context)?.position;
    if (!identical(position, _position)) {
      _position?.removeListener(_check);
      _position = position;
      _position?.addListener(_check);
    }
    WidgetsBinding.instance.addPostFrameCallback((_) => _check());
  }

  double _share() {
    final box = context.findRenderObject();
    if (box is! RenderBox || !box.attached || !box.hasSize) return 0;
    final item = box.localToGlobal(Offset.zero) & box.size;
    final scrollable = Scrollable.maybeOf(context)?.context.findRenderObject();
    final Rect viewport;
    if (scrollable is RenderBox && scrollable.attached && scrollable.hasSize) {
      viewport = scrollable.localToGlobal(Offset.zero) & scrollable.size;
    } else {
      viewport = Offset.zero & (MediaQuery.maybeSizeOf(context) ?? Size.zero);
    }
    return visibleShare(item, viewport);
  }

  void _check() {
    if (!mounted || _done) return;
    if (_share() >= visibleRatio) {
      _timer ??= Timer(visibleFor, () {
        _timer = null;
        if (!mounted || _done || _share() < visibleRatio) return;
        _done = true;
        widget.onSeen();
      });
    } else {
      _timer?.cancel();
      _timer = null;
    }
  }

  @override
  void dispose() {
    _position?.removeListener(_check);
    _timer?.cancel();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => widget.child;
}

/// The Studio feed (V5 §4.7, WP-M5.8): For you, Trending, New and Following,
/// ranked by the discovery engine; search in English, Bangla or Banglish;
/// saved deals; "Not for me" with a reason; feed settings.
class StudioFeed extends ConsumerStatefulWidget {
  const StudioFeed({super.key});

  @override
  ConsumerState<StudioFeed> createState() => _StudioFeedState();
}

const _savedTab = 'saved';
const _paidTab = 'paid_work';

/// M1: the Opportunities tabs on the phone, as on the web.
const List<String> _creatorTabs = <String>[
  'for_you',
  'following',
  'new',
  _paidTab,
  _savedTab,
];

class _StudioFeedState extends ConsumerState<StudioFeed>
    with WidgetsBindingObserver {
  final TextEditingController _search = TextEditingController();
  final List<DiscoveryPage> _pages = <DiscoveryPage>[];
  final Set<String> _hidden = <String>{};
  late final DiscoveryEvents _events;
  String _tab = feedSurfaces.first;
  String? _query;
  List<DiscoveryDeal>? _saved;
  ApiError? _error;
  bool _loading = false;
  int _generation = 0;

  @override
  void initState() {
    super.initState();
    _events = DiscoveryEvents(ref.read(discoveryRepositoryProvider));
    WidgetsBinding.instance.addObserver(this);
    unawaited(_load(reset: true));
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.paused ||
        state == AppLifecycleState.hidden) {
      _events.flush();
    }
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    _events.dispose();
    _search.dispose();
    super.dispose();
  }

  Future<void> _load({bool reset = false}) async {
    final repository = ref.read(discoveryRepositoryProvider);
    final generation = reset ? ++_generation : _generation;
    final cursor = reset || _pages.isEmpty ? null : _pages.last.nextCursor;
    setState(() {
      _loading = true;
      _error = null;
      if (reset) {
        _pages.clear();
        _saved = null;
      }
    });
    try {
      if (_query == null && _tab == _paidTab) {
        // M2: paid work is the early-access card while V6 is off; nothing to load.
      } else if (_query == null && _tab == _savedTab) {
        final items = await repository.saved();
        if (!mounted || generation != _generation) return;
        setState(() => _saved = items);
      } else {
        final page = _query != null
            ? await repository.search(_query!, cursor: cursor)
            : await repository.feed(_tab, cursor: cursor);
        if (!mounted || generation != _generation) return;
        setState(() => _pages.add(page));
      }
    } on ApiError catch (error) {
      if (mounted && generation == _generation) {
        setState(() => _error = error);
      }
    } finally {
      if (mounted && generation == _generation) {
        setState(() => _loading = false);
      }
    }
  }

  void _pick(String tab) {
    _search.clear();
    setState(() {
      _tab = tab;
      _query = null;
    });
    unawaited(_load(reset: true));
  }

  void _submit(String text) {
    final query = text.trim();
    if (query.isEmpty) {
      _pick(_tab);
      return;
    }
    // Only a hash of the words leaves the phone as a signal (§4.3).
    _events.track(<String, dynamic>{
      'type': 'search',
      'surface': 'search',
      'query_hash': queryHash(query),
    });
    setState(() => _query = query);
    unawaited(_load(reset: true));
  }

  Future<void> _open(DiscoveryDeal item, FeedPosition? where) async {
    if (where != null) {
      _events.track(<String, dynamic>{
        'type': 'open',
        'listing_id': item.id,
        ...where.toJson(),
      });
    }
    await Navigator.of(context).push(
      MaterialPageRoute<void>(
        builder: (_) => DealDetailScreen(deal: item.deal, where: where),
      ),
    );
  }

  Future<void> _settings() async {
    await showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      showDragHandle: true,
      builder: (_) => const FeedSettingsSheet(),
    );
    if (mounted) unawaited(_load(reset: true));
  }

  @override
  Widget build(BuildContext context) {
    final entries = <(DiscoveryDeal, FeedPosition?)>[
      if (_saved != null)
        for (final item in _saved!) (item, null)
      else
        for (final page in _pages)
          for (final item in page.items)
            if (!_hidden.contains(item.id)) (item, page.where(item)),
    ];
    final next = _query == null && _tab == _savedTab
        ? null
        : (_pages.isEmpty ? null : _pages.last.nextCursor);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        TextField(
          controller: _search,
          textInputAction: TextInputAction.search,
          onSubmitted: _submit,
          decoration: InputDecoration(
            labelText: context.tr('disc.search'),
            hintText: context.tr('disc.searchHint'),
            prefixIcon: const Icon(Icons.search_rounded),
            suffixIcon: _query == null
                ? null
                : IconButton(
                    tooltip: context.tr('disc.searchClear'),
                    icon: const Icon(Icons.close_rounded),
                    onPressed: () => _pick(_tab),
                  ),
          ),
        ),
        const SizedBox(height: EcomsbdSpacing.sm),
        // Five tabs: a row, not a lazy list, so each one is always there.
        SingleChildScrollView(
          scrollDirection: Axis.horizontal,
          child: Row(
            children: <Widget>[
              for (final tab in _creatorTabs)
                Padding(
                  padding: const EdgeInsets.only(right: 6),
                  child: ChoiceChip(
                    label: Text(
                      context.tr(
                        tab == _savedTab
                            ? 'disc.savedTitle'
                            : tab == _paidTab
                            ? 'cf.tab.paid_work'
                            : 'disc.tab.$tab',
                      ),
                    ),
                    selected: _query == null && _tab == tab,
                    onSelected: (_) => _pick(tab),
                  ),
                ),
            ],
          ),
        ),
        const SizedBox(height: EcomsbdSpacing.md),
        if (_query == null && _tab == _paidTab)
          const PaidWorkCard()
        else if (_error != null)
          GlassCard(
            child: EmptyState(
              icon: Icons.local_offer_outlined,
              title: context.tr('mkt.loadFailed'),
              message: _error!.displayMessage,
              actionLabel: context.tr('common.retry'),
              onAction: () => unawaited(_load(reset: true)),
            ),
          )
        else if (entries.isEmpty && _loading)
          const Center(child: EcomsLogoLoader(size: 72))
        else if (entries.isEmpty)
          GlassCard(
            child: EmptyState(
              icon: Icons.local_offer_outlined,
              title: context.tr(
                _query != null
                    ? 'disc.empty.search'
                    : _tab == _savedTab
                    ? 'disc.savedTitle'
                    : 'disc.empty.$_tab',
              ),
              message: context.tr('mkt.studio.feed'),
            ),
          )
        else
          for (final (item, where) in entries)
            Padding(
              key: ValueKey<String>('${where?.requestId}:${item.id}'),
              padding: const EdgeInsets.only(bottom: EcomsbdSpacing.sm),
              child: where == null
                  ? DiscoveryDealCard(
                      item: item,
                      onOpen: () => unawaited(_open(item, null)),
                    )
                  : ImpressionProbe(
                      onSeen: () => _events.impression(item.id, where),
                      child: DiscoveryDealCard(
                        item: item,
                        where: where,
                        onOpen: () => unawaited(_open(item, where)),
                        onHidden: () => setState(() => _hidden.add(item.id)),
                        onUnhidden: () =>
                            setState(() => _hidden.remove(item.id)),
                      ),
                    ),
            ),
        // M2: the shop carousels and paid-work cards of the loaded pages.
        if (_query == null && _tab != _savedTab && _tab != _paidTab)
          for (final page in _pages)
            for (final extra in page.extras)
              Padding(
                key: ValueKey<String>(
                  '${page.requestId}:x${extra['position']}',
                ),
                padding: const EdgeInsets.only(bottom: EcomsbdSpacing.sm),
                child: extra['item_kind'] == 'shop'
                    ? _ShopCarousel(
                        shops:
                            extra['shops'] as List<dynamic>? ??
                            const <dynamic>[],
                      )
                    : const PaidWorkCard(),
              ),
        if (next != null && entries.isNotEmpty)
          TextButton(
            onPressed: _loading ? null : () => unawaited(_load()),
            child: Text(context.tr('deal.feed.more')),
          ),
        Align(
          alignment: AlignmentDirectional.centerStart,
          child: TextButton.icon(
            onPressed: () => unawaited(_settings()),
            icon: const Icon(Icons.tune_rounded),
            label: Text(context.tr('disc.prefs')),
          ),
        ),
      ],
    );
  }
}

/// One deal in a feed: what it pays, why it is here, save and "Not for me".
class DiscoveryDealCard extends ConsumerStatefulWidget {
  const DiscoveryDealCard({
    required this.item,
    required this.onOpen,
    this.where,
    this.onHidden,
    this.onUnhidden,
    super.key,
  });

  final DiscoveryDeal item;
  final FeedPosition? where;
  final VoidCallback onOpen;
  final VoidCallback? onHidden;

  /// M6: Undo of "Not for me" (the snackbar's action).
  final VoidCallback? onUnhidden;

  @override
  ConsumerState<DiscoveryDealCard> createState() => _DiscoveryDealCardState();
}

class _DiscoveryDealCardState extends ConsumerState<DiscoveryDealCard> {
  late bool _saved = widget.item.saved;
  bool _busy = false;
  bool _why = false;

  Future<void> _toggleSave() async {
    final repository = ref.read(discoveryRepositoryProvider);
    final next = !_saved;
    setState(() {
      _busy = true;
      _saved = next;
    });
    try {
      if (next) {
        await repository.save(widget.item.id, where: widget.where);
      } else {
        await repository.unsave(widget.item.id);
      }
    } on ApiError catch (error) {
      if (!mounted) return;
      setState(() => _saved = !next);
      ScaffoldMessenger.maybeOf(
        context,
      )?.showSnackBar(SnackBar(content: Text(error.displayMessage)));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _hide() async {
    final reason = await showModalBottomSheet<String>(
      context: context,
      showDragHandle: true,
      builder: (sheet) => SafeArea(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: <Widget>[
            Padding(
              padding: const EdgeInsets.fromLTRB(
                EcomsbdSpacing.page,
                0,
                EcomsbdSpacing.page,
                EcomsbdSpacing.sm,
              ),
              child: Text(
                sheet.tr('disc.hideTitle'),
                style: EcomsbdType.sectionTitle,
              ),
            ),
            for (final reason in hideReasons)
              ListTile(
                title: Text(sheet.tr('disc.hide.$reason')),
                onTap: () => Navigator.of(sheet).pop(reason),
              ),
          ],
        ),
      ),
    );
    if (reason == null || !mounted) return;
    final messenger = ScaffoldMessenger.maybeOf(context);
    final hidden = context.tr('cf.hidden');
    final undo = context.tr('sf.undo');
    final repository = ref.read(discoveryRepositoryProvider);
    try {
      await ref
          .read(discoveryRepositoryProvider)
          .hide(widget.item.id, reason, where: widget.where);
      widget.onHidden?.call();
      messenger?.showSnackBar(
        SnackBar(
          content: Text(hidden),
          action: SnackBarAction(
            label: undo,
            onPressed: () => unawaited(
              repository.unhide(widget.item.id).then((_) {
                widget.onUnhidden?.call();
              }, onError: (Object _) {}),
            ),
          ),
        ),
      );
    } on ApiError catch (error) {
      messenger?.showSnackBar(SnackBar(content: Text(error.displayMessage)));
    }
  }

  @override
  Widget build(BuildContext context) {
    final bangla = activeAppLocale == AppLocale.bn;
    final item = widget.item;
    final deal = item.deal;
    final chips = <Widget>[
      for (final chip in item.chips)
        _ReasonChip(
          label: chip.text(bangla: bangla),
          color: EcomsbdColors.green,
        ),
      if (item.explore)
        _ReasonChip(
          label: context.tr('disc.explore'),
          color: EcomsbdColors.blue,
        ),
      if (item.itemKind == 'new_from_followed')
        _ReasonChip(
          label: context.tr('cf.newFromFollowed'),
          color: EcomsbdColors.orange,
        ),
    ];
    final whyLines = <String>[
      for (final chip in item.chips) chip.text(bangla: bangla),
      if (item.itemKind == 'new_from_followed')
        context.tr('cf.newFromFollowed'),
      if (item.explore) context.tr('disc.explore'),
    ];
    return GlassCard(
      onTap: widget.onOpen,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          Text(
            deal.title(bangla: bangla),
            style: EcomsbdType.sectionTitle,
            maxLines: 2,
            overflow: TextOverflow.ellipsis,
          ),
          const SizedBox(height: 4),
          Text(
            '${context.tr('deal.perDelivered', <String, Object?>{'amount': Money(deal.perDeliveredPaisa).format()})} · ${deal.sellerName}',
            style: EcomsbdType.caption,
          ),
          if (chips.isNotEmpty) ...<Widget>[
            const SizedBox(height: 8),
            Wrap(spacing: 6, runSpacing: 6, children: chips),
          ],
          // M4: "Why this?" lists the card's reasons in plain words, from the
          // same real features as its chips.
          if (whyLines.isNotEmpty) ...<Widget>[
            Align(
              alignment: AlignmentDirectional.centerStart,
              child: TextButton(
                onPressed: () => setState(() => _why = !_why),
                child: Text(context.tr('sf.whyThis')),
              ),
            ),
            if (_why)
              for (final line in whyLines)
                Padding(
                  padding: const EdgeInsets.only(bottom: 2),
                  child: Text('• $line', style: EcomsbdType.caption),
                ),
          ],
          const SizedBox(height: 4),
          Row(
            children: <Widget>[
              if (deal.myStatus != null)
                Text(
                  context.tr('deal.feed.taken'),
                  style: EcomsbdType.caption.copyWith(
                    color: EcomsbdColors.green,
                  ),
                ),
              const Spacer(),
              if (widget.onHidden != null)
                TextButton(
                  onPressed: _busy ? null : () => unawaited(_hide()),
                  child: Text(context.tr('disc.hide')),
                ),
              IconButton(
                tooltip: context.tr(_saved ? 'disc.saved' : 'disc.save'),
                onPressed: _busy ? null : () => unawaited(_toggleSave()),
                icon: Icon(
                  _saved
                      ? Icons.bookmark_rounded
                      : Icons.bookmark_border_rounded,
                  color: _saved ? EcomsbdColors.orange : null,
                ),
              ),
            ],
          ),
        ],
      ),
    );
  }
}

class _ReasonChip extends StatelessWidget {
  const _ReasonChip({required this.label, required this.color});

  final String label;
  final Color color;

  @override
  Widget build(BuildContext context) {
    return DecoratedBox(
      decoration: BoxDecoration(
        color: color.withValues(alpha: 0.11),
        borderRadius: BorderRadius.circular(999),
      ),
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
        child: Text(label, style: EcomsbdType.caption.copyWith(color: color)),
      ),
    );
  }
}

/// Feed settings (§4.10): categories to keep out of every feed, the morning
/// digest, and the sellers followed.
class FeedSettingsSheet extends ConsumerStatefulWidget {
  const FeedSettingsSheet({super.key});

  @override
  ConsumerState<FeedSettingsSheet> createState() => _FeedSettingsSheetState();
}

class _FeedSettingsSheetState extends ConsumerState<FeedSettingsSheet> {
  Set<String>? _muted;
  bool? _digest;
  bool _busy = false;
  String? _message;

  Future<void> _save() async {
    setState(() {
      _busy = true;
      _message = null;
    });
    try {
      await ref
          .read(discoveryRepositoryProvider)
          .savePreferences(
            mutedCategories: _muted?.toList(),
            digestOff: _digest == null ? null : !_digest!,
          );
      ref.invalidate(discoveryPreferencesProvider);
      if (!mounted) return;
      Navigator.of(context).pop();
    } on ApiError catch (error) {
      if (mounted) setState(() => _message = error.displayMessage);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _unfollow(String id) async {
    try {
      await ref.read(discoveryRepositoryProvider).unfollow(id);
      ref.invalidate(followsProvider);
    } on ApiError catch (error) {
      if (mounted) setState(() => _message = error.displayMessage);
    }
  }

  @override
  Widget build(BuildContext context) {
    final bangla = activeAppLocale == AppLocale.bn;
    final prefs = ref.watch(discoveryPreferencesProvider).asData?.value;
    final categories =
        ref.watch(_feedCategoriesProvider).asData?.value ??
        const <MarketCategory>[];
    final follows =
        ref.watch(followsProvider).asData?.value ?? const <FollowedSeller>[];
    final muted = _muted ?? prefs?.mutedCategories.toSet() ?? <String>{};
    final digest = _digest ?? !(prefs?.digestOff ?? false);
    return SafeArea(
      child: SingleChildScrollView(
        padding: const EdgeInsets.fromLTRB(
          EcomsbdSpacing.page,
          0,
          EcomsbdSpacing.page,
          EcomsbdSpacing.lg,
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: <Widget>[
            Text(context.tr('disc.prefs'), style: EcomsbdType.sectionTitle),
            const SizedBox(height: EcomsbdSpacing.sm),
            Text(context.tr('disc.prefsMuted'), style: EcomsbdType.caption),
            const SizedBox(height: 6),
            Wrap(
              spacing: 6,
              runSpacing: 6,
              children: <Widget>[
                for (final category in categories)
                  FilterChip(
                    label: Text(bangla ? category.nameBn : category.nameEn),
                    selected: muted.contains(category.slug),
                    onSelected: (on) => setState(() {
                      final next = Set<String>.of(muted);
                      on ? next.add(category.slug) : next.remove(category.slug);
                      _muted = next;
                    }),
                  ),
              ],
            ),
            SwitchListTile(
              contentPadding: EdgeInsets.zero,
              title: Text(context.tr('disc.prefsDigest')),
              value: digest,
              onChanged: (on) => setState(() => _digest = on),
            ),
            if (_message != null) Text(_message!, style: EcomsbdType.caption),
            FilledButton(
              onPressed: _busy || prefs == null
                  ? null
                  : () => unawaited(_save()),
              child: Text(context.tr('disc.prefsSave')),
            ),
            if (follows.isNotEmpty) ...<Widget>[
              const SizedBox(height: EcomsbdSpacing.md),
              Text(
                context.tr('disc.followsTitle'),
                style: EcomsbdType.sectionTitle,
              ),
              for (final follow in follows)
                ListTile(
                  contentPadding: EdgeInsets.zero,
                  title: Text(follow.sellerName),
                  trailing: TextButton(
                    onPressed: () => unawaited(_unfollow(follow.id)),
                    child: Text(context.tr('disc.unfollow')),
                  ),
                ),
            ],
          ],
        ),
      ),
    );
  }
}

/// M2: "Shops you may like" (none the creator already follows).
class _ShopCarousel extends StatelessWidget {
  const _ShopCarousel({required this.shops});

  final List<dynamic> shops;

  @override
  Widget build(BuildContext context) => GlassCard(
    key: const ValueKey<String>('shop-carousel'),
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        Text(context.tr('cf.shops'), style: EcomsbdType.sectionTitle),
        const SizedBox(height: EcomsbdSpacing.sm),
        SizedBox(
          height: 72,
          child: ListView(
            scrollDirection: Axis.horizontal,
            children: <Widget>[
              for (final raw in shops)
                if (raw is Map<String, dynamic>)
                  Container(
                    width: 150,
                    margin: const EdgeInsets.only(right: EcomsbdSpacing.sm),
                    padding: const EdgeInsets.all(EcomsbdSpacing.sm),
                    decoration: BoxDecoration(
                      border: Border.all(color: EcomsbdColors.stroke),
                      borderRadius: EcomsbdRadii.card,
                    ),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: <Widget>[
                        Text(
                          '${raw['name'] ?? ''}',
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          style: const TextStyle(fontWeight: FontWeight.w600),
                        ),
                        Text(
                          context.tr('cf.shopDeals', <String, Object?>{
                            'n': raw['live_deals'] ?? 0,
                          }),
                          style: Theme.of(context).textTheme.bodySmall,
                        ),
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

/// M2: paid work while V6 is off: "Early access"; the button records interest only and
/// never shows an error.
class PaidWorkCard extends ConsumerStatefulWidget {
  const PaidWorkCard({super.key});

  @override
  ConsumerState<PaidWorkCard> createState() => _PaidWorkCardState();
}

class _PaidWorkCardState extends ConsumerState<PaidWorkCard> {
  bool _sent = false;

  @override
  Widget build(BuildContext context) => GlassCard(
    key: const ValueKey<String>('paid-work'),
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        Row(
          children: <Widget>[
            Expanded(
              child: Text(
                context.tr('cf.paidTitle'),
                style: EcomsbdType.sectionTitle,
              ),
            ),
            Chip(label: Text(context.tr('cf.paidEarly'))),
          ],
        ),
        Text(context.tr('cf.paidEarlyBody')),
        const SizedBox(height: EcomsbdSpacing.sm),
        if (_sent)
          Text(context.tr('cf.paidThanks'))
        else
          FilledButton(
            onPressed: () {
              unawaited(
                ref
                    .read(discoveryRepositoryProvider)
                    .paidInterest()
                    .catchError((Object _) {}),
              );
              setState(() => _sent = true);
            },
            child: Text(context.tr('cf.paidWant')),
          ),
      ],
    ),
  );
}
