import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../data/market/market.dart' show marketCategoriesProvider;
import '../../data/market/market_v2.dart' show platformLabel;
import '../../data/market/market_v2_api.dart';
import '../../data/seller/creators.dart';
import '../../data/seller/payments.dart' show plainDigits;
import '../market_v2/mv_ui.dart';
import 'creators_tab.dart' show goalName;
import 'seller_ui.dart';

const List<String> _platforms = <String>[
  'youtube',
  'facebook_page',
  'instagram',
  'tiktok',
];

/// The filters with other words.
CreatorSearch withWords(CreatorSearch f, String words) => CreatorSearch(
  q: words,
  platform: f.platform,
  niche: f.niche,
  verified: f.verified,
  available: f.available,
  following: f.following,
  sort: f.sort,
  minFollowers: f.minFollowers,
  minViews: f.minViews,
  maxPriceTaka: f.maxPriceTaka,
);

/// The search of one tab for one goal: a paid goal is a format and may have a price.
CreatorSearch findSearch(
  CreatorSearch f, {
  required String goal,
  required String tab,
  int limit = 24,
}) {
  final paid = goal != sellGoal;
  return CreatorSearch(
    q: f.q,
    platform: f.platform,
    niche: f.niche,
    verified: f.verified,
    available: f.available,
    following: f.following,
    sort: sortsFor(goal).contains(f.sort) ? f.sort : 'recommended',
    priceFormat: paid ? goal : null,
    minFollowers: f.minFollowers,
    minViews: f.minViews,
    maxPriceTaka: paid ? f.maxPriceTaka : null,
    format: paid ? goal : null,
    working: tab == 'working',
    joined: tab == 'new',
    limit: limit,
  );
}

/// How many filters are on; the goal has its chip and the order is no filter.
int filtersOn(CreatorSearch f) => <bool>[
  f.q.isNotEmpty,
  f.niche != null,
  f.platform != null,
  f.verified,
  f.available,
  f.following,
  f.minFollowers != null,
  f.minViews != null,
  f.maxPriceTaka != null,
].where((on) => on).length;

/// Every filter of the search, from the bottom of the screen (M7). The button says how many
/// creators there are for what is set now, so nobody goes to an empty list.
class FindFilters extends ConsumerStatefulWidget {
  const FindFilters({
    required this.filters,
    required this.goal,
    required this.tab,
    super.key,
  });

  final CreatorSearch filters;
  final String goal;
  final String tab;

  @override
  ConsumerState<FindFilters> createState() => _FindFiltersState();
}

class _FindFiltersState extends ConsumerState<FindFilters> {
  late CreatorSearch _f = widget.filters;
  late String _goal = widget.goal;
  late final TextEditingController _followers = _number(_f.minFollowers);
  late final TextEditingController _views = _number(_f.minViews);
  late final TextEditingController _price = _number(_f.maxPriceTaka);

  /// What the number on the button is about; it follows the fields a little later.
  late CreatorSearch _asked = _wanted(limit: 1);
  Timer? _timer;

  static TextEditingController _number(int? value) =>
      TextEditingController(text: value == null ? '' : '$value');

  @override
  void dispose() {
    _timer?.cancel();
    _followers.dispose();
    _views.dispose();
    _price.dispose();
    super.dispose();
  }

  bool get _paid => widget.goal != sellGoal;

  /// QA-05: a number nobody can read is said, never dropped from the search.
  static bool _wrong(TextEditingController field) {
    final text = plainDigits(field.text).trim().replaceAll(',', '');
    return text.isNotEmpty && !RegExp(r'^\d{1,9}$').hasMatch(text);
  }

  static int? _read(TextEditingController field) =>
      int.tryParse(plainDigits(field.text).trim().replaceAll(',', ''));

  bool get _bad =>
      _wrong(_followers) || _wrong(_views) || (_paid && _wrong(_price));

  CreatorSearch _with({
    String? Function()? niche,
    String? Function()? platform,
    String? sort,
    bool? verified,
    bool? available,
    bool? following,
  }) => CreatorSearch(
    q: _f.q,
    platform: platform == null ? _f.platform : platform(),
    niche: niche == null ? _f.niche : niche(),
    verified: verified ?? _f.verified,
    available: available ?? _f.available,
    following: following ?? _f.following,
    sort: sort ?? _f.sort,
    minFollowers: _read(_followers),
    minViews: _read(_views),
    maxPriceTaka: _read(_price),
  );

  CreatorSearch _wanted({int limit = 24}) => findSearch(
    _with(),
    goal: _goal,
    tab: widget.tab == 'saved' ? 'you' : widget.tab,
    limit: limit,
  );

  void _set(CreatorSearch next) {
    setState(() => _f = next);
    _timer?.cancel();
    _timer = Timer(const Duration(milliseconds: 350), () {
      if (mounted && !_bad) setState(() => _asked = _wanted(limit: 1));
    });
  }

  void _clear() {
    for (final field in <TextEditingController>[_followers, _views, _price]) {
      field.clear();
    }
    _set(CreatorSearch(sort: _f.sort));
  }

  @override
  Widget build(BuildContext context) {
    final categories = ref.watch(marketCategoriesProvider).valueOrNull;
    final answer = ref.watch(creatorSearchProvider(_asked));
    final total = _asked == _wanted(limit: 1)
        ? answer.valueOrNull?.total
        : null;
    Widget number(TextEditingController field, String name, {String? hint}) =>
        SlField(
          controller: field,
          name: context.mv(name),
          keyboard: TextInputType.number,
          hint: hint == null ? null : context.mv(hint),
          bad: _wrong(field) ? context.mv('hire.ex.wrongNumber') : null,
          onChanged: (_) => _set(_with()),
        );
    return SlSheet(
      key: const ValueKey<String>('find-filter-sheet'),
      title: context.mv('mv.x.filters'),
      foot: Row(
        children: <Widget>[
          SlButton(
            context.mv('empty.clear'),
            key: const ValueKey<String>('filters-clear'),
            onPressed: _clear,
          ),
          const SizedBox(width: 10),
          Expanded(
            child: SlButton.main(
              total == null
                  ? context.mv('s.find.show')
                  : context.mv('s.find.showN', <String, Object?>{
                      'n': total,
                      'count': context.digits(total),
                    }),
              key: const ValueKey<String>('filters-show'),
              onPressed: _bad
                  ? null
                  : () => Navigator.of(
                      context,
                    ).pop((filters: _with(), goal: _goal)),
            ),
          ),
        ],
      ),
      children: <Widget>[
        SlSelect(
          name: context.mv('hire.ex.niche'),
          value: _f.niche ?? '',
          items: <(String, String)>[
            ('', context.mv('hire.ex.any')),
            for (final one in categories ?? const [])
              (one.slug, context.bangla ? one.nameBn : one.nameEn),
            if (_f.niche case final String niche
                when !(categories ?? const []).any((one) => one.slug == niche))
              (niche, context.niche(niche)),
          ],
          onChanged: (value) =>
              _set(_with(niche: () => value.isEmpty ? null : value)),
        ),
        SlSelect(
          name: context.mv('hire.rc.platform'),
          value: _f.platform ?? '',
          items: <(String, String)>[
            ('', context.mv('hire.ex.any')),
            for (final one in _platforms) (one, platformLabel(one)),
          ],
          onChanged: (value) =>
              _set(_with(platform: () => value.isEmpty ? null : value)),
        ),
        if (_paid)
          SlSelect(
            name: context.mv('hire.rc.format'),
            value: _goal,
            items: <(String, String)>[
              for (final code in formatCodes)
                if (code != 'COMMISSION_ONLY') (code, goalName(context, code)),
            ],
            onChanged: (value) {
              _goal = value;
              _set(_with());
            },
          ),
        number(_followers, 'hire.ex.minFollowers'),
        number(_views, 'hire.ex.minViews'),
        if (_paid)
          number(_price, 'hire.ex.maxPrice', hint: 'hire.ex.maxPriceHint'),
        SlSelect(
          name: context.mv('mv.x.sort'),
          value: sortsFor(_goal).contains(_f.sort) ? _f.sort : 'recommended',
          items: <(String, String)>[
            for (final sort in sortsFor(_goal))
              (sort, context.mv(findSorts[sort]!)),
          ],
          onChanged: (value) => _set(_with(sort: value)),
        ),
        SlCheck(
          context.mv('hire.ex.verified'),
          on: _f.verified,
          onChanged: (on) => _set(_with(verified: on)),
        ),
        SlCheck(
          context.mv('hire.ex.available'),
          on: _f.available,
          onChanged: (on) => _set(_with(available: on)),
        ),
        SlCheck(
          context.mv('s.find.followed'),
          on: _f.following,
          onChanged: (on) => _set(_with(following: on)),
        ),
      ],
    );
  }
}
