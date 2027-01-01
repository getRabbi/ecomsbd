import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../app/providers.dart';
import '../../data/hire/work.dart';
import '../../data/market/deals.dart'
    show earningsRepositoryProvider, rateLabel;
import '../../data/market/listings.dart' show earnFromTerms;
import '../../data/market/market_v2.dart' show jsonRows, platformLabel;
import '../../data/market/market_v2_api.dart' show sellerCountsProvider;
import '../../data/network/features.dart';
import '../../data/seller/home.dart' show sellerFirstProvider;
import '../../data/seller/jobs.dart';
import '../hire/campaign_screens.dart';
import '../hire/hire_page.dart' show showNotDone;
import '../hire/hire_screens.dart' show HireScreen;
import '../market_seller/listing_screen.dart';
import '../market_v2/mv_ui.dart';
import '../orders/order_detail_screen.dart';
import 'chats_screen.dart';
import 'pay_screen.dart';
import 'post_screen.dart';
import 'review_screen.dart';
import 'seller_go.dart';
import 'seller_ui.dart';

/// Work (`PhoneWork`): paid jobs on their five steps, products, requests, what is over.
class SellerWorkTab extends ConsumerWidget {
  const SellerWorkTab({required this.onNavigate, super.key});

  final ValueChanged<String> onNavigate;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final me = ref.watch(authControllerProvider).profile;
    // D9: without paid jobs there is no Jobs tab at all; a shop that has some keeps them.
    final hiring = featureOpen(me, 'direct_hire');
    final hires = ref.watch(hireListProvider);
    final jobs = hiring || (me?.hiresOpen ?? false);
    final asked = ref.watch(workPartProvider);
    final part =
        !jobs && (asked == null || asked == 'jobs' || asked == 'finished')
        ? 'products'
        : asked ?? 'jobs';
    final counts = ref.watch(sellerCountsProvider).valueOrNull;
    final sorted = sortJobs(
      hires.valueOrNull ?? const <HireRow>[],
      DateTime.now(),
    );
    int count(String key) => (counts?[key] as num?)?.toInt() ?? 0;
    final numbers = <String, int>{
      'jobs': hires.hasValue ? sorted.running.length : count('jobs'),
      'products': count('live'),
      'requests': count('asked'),
    };
    void find() {
      ref.read(findGoalProvider.notifier).state = 'SHORT_VIDEO';
      onNavigate('creators');
    }

    return SellerTabBody(
      key: const ValueKey<String>('seller-work'),
      onRefresh: () async {
        ref
          ..invalidate(hireListProvider)
          ..invalidate(sellerProductsProvider)
          ..invalidate(sellerAsksProvider)
          ..invalidate(sellerCountsProvider);
        await ref.read(hireListProvider.future);
      },
      top: SlTabs(
        at: part,
        onTap: (key) => ref.read(workPartProvider.notifier).state = key,
        tabs: <(String, String)>[
          for (final key in <String>[
            if (jobs) 'jobs',
            'products',
            'requests',
            if (jobs) 'finished',
          ])
            (
              key,
              '${context.mv('s.work.tab.$key')}'
                  '${(numbers[key] ?? 0) > 0 ? ' (${context.digits(numbers[key])})' : ''}',
            ),
        ],
      ),
      children: switch (part) {
        'products' => <Widget>[
          const _Requests(quiet: true),
          const _Products(),
          SlButton(
            context.mv('s.work.post'),
            key: const ValueKey<String>('post-listing'),
            tone: SlTone.tint,
            big: true,
            onPressed: () => openPost(context),
          ),
          if (!jobs) const _Many(),
        ],
        'requests' => <Widget>[
          const _Requests(),
          const _Claims(),
          const _Invites(),
          const _Samples(),
        ],
        'finished' => <Widget>[
          _Finished(hires: hires, jobs: sorted.finished, hiring: hiring),
        ],
        _ => <Widget>[
          if (!hires.hasValue)
            hires.hasError
                ? MvError(
                    hires.error!,
                    onRetry: () => ref.invalidate(hireListProvider),
                  )
                : const MvWait(height: 420)
          else if (sorted.running.isEmpty)
            SlCard(
              children: <Widget>[
                SlNothing(
                  context.mv('s.job.none'),
                  hint: context.mv(hiring ? 's.job.noneHint' : 's.job.noneOff'),
                ),
              ],
            )
          else
            for (final job in sorted.running)
              _JobCard(job, key: ValueKey<String>('job-${job.hire.id}')),
          if (hiring)
            SlButton(
              context.mv('s.work.hire'),
              key: const ValueKey<String>('hire-find'),
              tone: SlTone.tint,
              big: true,
              onPressed: find,
            ),
          const _Many(),
        ],
      },
    );
  }
}

// ----------------------------------------------------------------------- jobs ---

/// What the job costs, as the creator gets it: agreed, at most, or per order.
String jobSum(BuildContext context, HireRow hire) {
  final sum = context.taka(hire.fundingPaisa);
  if (hire.protection == 'COMMISSION_ONLY') {
    return context.mv('mv.p.commission');
  }
  final model = hire.json['pricing_model'] ?? hire.terms['pricing_model'];
  return model == 'FLAT' || model == null
      ? sum
      : context.mv('mv.p.upTo', <String, Object?>{'price': sum});
}

/// The sentence under a job's steps, with its day.
String jobLine(BuildContext context, SellerJob job) =>
    context.mv('s.job.line.${job.now.line}', <String, Object?>{
      'name': job.hire.firstName,
      'when': job.now.due == null ? '' : context.weekday(job.now.due!),
      'sum': context.taka(job.hire.owed?.amountPaisa ?? 0),
    });

/// Does what the job waits for: the draft, the payment, a message, else its own page.
void openJob(BuildContext context, SellerJob job, {bool page = false}) {
  final hire = job.hire;
  void open(Widget page) => unawaited(openSeller<void>(context, page));
  final payment = hire.milestones
      .where((m) => m['state'] == 'DUE' && m['i_pay'] == true)
      .firstOrNull;
  if (page) {
    open(HireScreen(hireId: hire.id));
  } else if (job.now.act == 'watch') {
    open(ReviewScreen(hireId: hire.id));
  } else if (job.now.act == 'pay' && payment != null) {
    open(PayScreen(paymentId: '${payment['id']}'));
  } else if (job.now.act == 'message' && hire.threadId != null) {
    openChat(context, hire.threadId!);
  } else {
    open(HireScreen(hireId: hire.id));
  }
}

/// One running job: who, for how much, its step of the five, what happens next, one button.
class _JobCard extends StatelessWidget {
  const _JobCard(this.job, {super.key});

  final SellerJob job;

  @override
  Widget build(BuildContext context) {
    final (:hire, :now) = job;
    final name = <String, Object?>{'name': hire.firstName};
    final act = now.act == 'message' && hire.threadId == null
        ? 'open'
        : now.act;
    final button = SlButton(
      context.mv('s.job.do.$act', name),
      key: ValueKey<String>('job-do-${hire.id}'),
      tone: now.mine ? SlTone.main : SlTone.plain,
      big: true,
      onPressed: () => openJob(context, job),
    );
    return SlCard(
      strong: now.mine,
      onTap: () => openJob(context, job, page: true),
      children: <Widget>[
        SlLine(
          lead: SlPicture(name: hire.counterpart, url: hire.photo, size: 46),
          title: context.jobTitle(hire.title),
          sub: '${hire.counterpart}, ${jobSum(context, hire)}',
        ),
        SlSteps(
          of: jobSteps.length,
          at: now.at,
          label: now.at == null || now.at! >= jobSteps.length
              ? context.mv('s.job.done')
              : '${context.digits(now.at! + 1)}/${context.digits(jobSteps.length)}: ${context.mv('s.job.step.${jobSteps[now.at!]}')}',
        ),
        Text(jobLine(context, job), style: slText),
        button,
      ],
    );
  }
}

class _Finished extends ConsumerWidget {
  const _Finished({
    required this.hires,
    required this.jobs,
    required this.hiring,
  });

  final AsyncValue<List<HireRow>> hires;
  final List<SellerJob> jobs;
  final bool hiring;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    if (!hires.hasValue) {
      return hires.hasError
          ? MvError(
              hires.error!,
              onRetry: () => ref.invalidate(hireListProvider),
            )
          : const MvWait(height: 300);
    }
    return SlCard(
      children: <Widget>[
        if (jobs.isEmpty)
          SlNothing(
            context.mv('s.job.noneDone'),
            hint: context.mv('s.job.noneDoneHint'),
          )
        else
          SlRows(
            children: <Widget>[
              for (final job in jobs)
                MvColumn(
                  gap: 8,
                  children: <Widget>[
                    SlLine(
                      key: ValueKey<String>('done-${job.hire.id}'),
                      lead: SlPicture(
                        name: job.hire.counterpart,
                        url: job.hire.photo,
                      ),
                      title: context.jobTitle(job.hire.title),
                      sub: <String>[
                        job.hire.counterpart,
                        context.format(job.hire.format),
                        if (job.now.at == 5) jobSum(context, job.hire),
                      ].join(', '),
                      onTap: () => openJob(context, job, page: true),
                    ),
                    Text(jobLine(context, job), style: slHint),
                    if (hiring && job.now.at == 5 && job.hire.handle != null)
                      Align(
                        alignment: AlignmentDirectional.centerStart,
                        child: SlButton(
                          context.mv('s.job.again'),
                          onPressed: () => openCreator(
                            context,
                            job.hire.handle!,
                            goal: job.hire.format,
                          ),
                        ),
                      ),
                  ],
                ),
            ],
          ),
      ],
    );
  }
}

final _askedForProvider = FutureProvider.autoDispose<Set<String>>(
  (ref) async => <String>{
    for (final row in jsonRows(
      (await ref.watch(apiClientProvider).get('/early-access'))['items'],
    ))
      '${row['feature']}',
  },
);

/// The one line about a brief for many (D9): a place on the waiting list while it is not
/// open for this shop.
class _Many extends ConsumerStatefulWidget {
  const _Many();

  @override
  ConsumerState<_Many> createState() => _ManyState();
}

class _ManyState extends ConsumerState<_Many> {
  bool _busy = false;

  Future<void> _join() async {
    setState(() => _busy = true);
    try {
      await ref
          .read(apiClientProvider)
          .post(
            '/early-access',
            body: const <String, dynamic>{'feature': 'campaigns'},
          );
      ref.invalidate(_askedForProvider);
    } on Object catch (error) {
      if (mounted) showNotDone(context, error);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final open = featureOpen(
      ref.watch(authControllerProvider).profile,
      'campaigns',
    );
    final listed =
        !open &&
        (ref.watch(_askedForProvider).valueOrNull?.contains('campaigns') ??
            false);
    return SlCard(
      key: const ValueKey<String>('many-at-once'),
      children: <Widget>[
        Text(context.mv('s.find.way.brief'), style: slStrong),
        Text(context.mv(open ? 's.job.manyOpen' : 's.job.many'), style: slHint),
        Align(
          alignment: AlignmentDirectional.centerStart,
          child: open
              ? Wrap(
                  spacing: 8,
                  runSpacing: 8,
                  children: <Widget>[
                    SlButton(
                      context.mv('s.job.write'),
                      onPressed: opensSeller(
                        context,
                        () => const NewHireCampaignScreen(),
                      ),
                    ),
                    SlButton(
                      context.mv('s.brief.open'),
                      onPressed: opensSeller(
                        context,
                        () => const HireCampaignsScreen(),
                      ),
                    ),
                  ],
                )
              : listed
              ? SlPill(context.mv('s.job.listed'), tone: SlPillTone.good)
              : SlButton(
                  context.mv('s.job.join'),
                  busy: _busy,
                  onPressed: () => unawaited(_join()),
                ),
        ),
      ],
    );
  }
}

// ------------------------------------------------------------------- products ---

String thingOf(BuildContext context, Object? listing) {
  final row = listing is Json ? listing : const <String, dynamic>{};
  final bn = row['title_bn'] as String?;
  return context.bangla && bn != null && bn.isNotEmpty
      ? bn
      : row['title_en'] as String? ?? '';
}

class _Products extends ConsumerStatefulWidget {
  const _Products();

  @override
  ConsumerState<_Products> createState() => _ProductsState();
}

class _ProductsState extends ConsumerState<_Products> {
  String? _busy;

  Future<void> _act(String id, String action) async {
    setState(() => _busy = id);
    try {
      await ref.read(apiClientProvider).post('/market/listings/$id/$action');
      ref
        ..invalidate(sellerProductsProvider)
        ..invalidate(sellerCountsProvider);
    } on Object catch (error) {
      if (mounted) showNotDone(context, error);
    } finally {
      if (mounted) setState(() => _busy = null);
    }
  }

  /// Ending cannot be taken back, so it asks once more.
  Future<void> _end(String id) async {
    final sure = await askSeller<bool>(
      context,
      title: context.mv('s.prod.end'),
      builder: (context) => MvColumn(
        gap: 12,
        children: <Widget>[
          Text(context.mv('s.prod.endSure'), style: slText),
          SlButton.main(
            context.mv('s.prod.end'),
            big: true,
            onPressed: () => Navigator.of(context).pop(true),
          ),
        ],
      ),
    );
    if (sure ?? false) await _act(id, 'end');
  }

  @override
  Widget build(BuildContext context) {
    final answer = ref.watch(sellerProductsProvider);
    final rows = answer.valueOrNull;
    if (rows == null) {
      return answer.hasError
          ? MvError(
              answer.error!,
              onRetry: () => ref.invalidate(sellerProductsProvider),
            )
          : const MvWait(height: 300);
    }
    if (rows.isEmpty) {
      return SlCard(
        children: <Widget>[
          SlNothing(
            context.mv('s.prod.none'),
            hint: context.mv('s.prod.noneHint'),
          ),
        ],
      );
    }
    return MvColumn(
      gap: slGap,
      children: <Widget>[for (final row in rows) _product(context, row)],
    );
  }

  Widget _product(BuildContext context, Json row) {
    final id = row['id'] as String;
    final state = productState(row);
    final made = row['results'] as Json? ?? const <String, dynamic>{};
    int n(String key) => (made[key] as num?)?.toInt() ?? 0;
    final price = (row['display_price_paisa'] as num?)?.toInt() ?? 0;
    final terms = row['terms'] as Json?;
    final status = row['status'] as String?;
    final photo = (row['image_urls'] as List<dynamic>?)?.firstOrNull;
    final reason = row['moderation_reason'] as String?;
    return SlCard(
      key: ValueKey<String>('product-$id'),
      children: <Widget>[
        SlLine(
          lead: SlPicture(
            name: thingOf(context, row),
            url: photo is String ? photo : null,
            size: 54,
          ),
          title: thingOf(context, row),
          sub: context.mv('s.prod.price', <String, Object?>{
            'sum': context.taka(price),
          }),
          onTap: () => unawaited(
            openSeller<void>(context, ListingScreen(listingId: id)),
          ),
        ),
        Align(
          alignment: AlignmentDirectional.centerStart,
          child: SlPill(
            context.mv('s.prod.is.$state', <String, Object?>{'n': n('stock')}),
            tone: switch (state) {
              'on' => SlPillTone.good,
              'low' || 'draft' || 'review' => SlPillTone.wait,
              'out' || 'rejected' => SlPillTone.bad,
              _ => SlPillTone.plain,
            },
          ),
        ),
        if (status == 'REJECTED' && reason != null) Text(reason, style: slHint),
        const Divider(height: 1, color: slLine),
        if (terms != null)
          SlSum(
            context.mv('s.prod.earns'),
            <String>[
              context.taka(earnFromTerms(terms, price)),
              if (terms['basis'] != 'FIXED') context.digits(rateLabel(terms)),
            ].join(', '),
          ),
        SlSum(context.mv('nav.creators'), context.digits(n('creators_count'))),
        SlSum(context.mv('s.prod.delivered'), context.digits(n('delivered'))),
        SlSum(context.mv('s.prod.sales'), context.taka(n('sales_paisa'))),
        if (status != 'ENDED')
          Wrap(
            spacing: 8,
            runSpacing: 8,
            children: <Widget>[
              if (status == 'PAUSED')
                SlButton(
                  context.mv('s.prod.resume'),
                  tone: SlTone.tint,
                  busy: _busy == id,
                  onPressed: () => unawaited(_act(id, 'resume')),
                ),
              SlButton(
                context.mv('s.prod.edit'),
                onPressed: opensSeller(
                  context,
                  () => PostProductScreen(listingId: id),
                ),
              ),
              if (status == 'ACTIVE')
                SlButton(
                  context.mv('s.prod.pause'),
                  busy: _busy == id,
                  onPressed: () => unawaited(_act(id, 'pause')),
                ),
              SlButton(
                context.mv('s.prod.end'),
                onPressed: () => unawaited(_end(id)),
              ),
            ],
          ),
      ],
    );
  }
}

// ------------------------------------------------------------------- requests ---

/// What is known about somebody who wants to sell, measured only.
List<String> knownAbout(BuildContext context, Json who) {
  int? n(String key) => (who[key] as num?)?.toInt();
  return <String>[
    if (who['platform'] != null) platformLabel(who['platform'] as String?),
    if ((n('followers') ?? 0) > 0)
      context.mv('s.req.followers', <String, Object?>{
        'count': context.short(n('followers')!),
      }),
    if ((n('median_views') ?? 0) > 0)
      context.mv('s.req.views', <String, Object?>{
        'count': context.short(n('median_views')!),
      }),
    if (n('arrive_bps') != null)
      context.mv('s.req.arrive', <String, Object?>{
        'pct': (n('arrive_bps')! / 100).round(),
      }),
  ];
}

Json _who(Json row) => row['counterpart'] as Json? ?? const <String, dynamic>{};

String _first(Json who) =>
    '${who['name'] ?? ''}'.trim().split(RegExp(r'\s+')).first;

/// Creators who want to sell a product, and the ones who ask for a sample.
class _Requests extends ConsumerStatefulWidget {
  const _Requests({this.quiet = false});

  /// On the products' tab: nothing is said while nobody waits.
  final bool quiet;

  @override
  ConsumerState<_Requests> createState() => _RequestsState();
}

class _RequestsState extends ConsumerState<_Requests> {
  String? _busy;

  Future<void> _answer(String path, Json body) async {
    setState(() => _busy = path);
    try {
      await ref.read(apiClientProvider).post('/market/$path', body: body);
      ref
        ..invalidate(sellerAsksProvider)
        ..invalidate(sellerCountsProvider)
        ..invalidate(sellerFirstProvider)
        ..invalidate(sellerProductsProvider);
    } on Object catch (error) {
      if (mounted) showNotDone(context, error);
    } finally {
      if (mounted) setState(() => _busy = null);
    }
  }

  @override
  Widget build(BuildContext context) {
    final asked = ref.watch(sellerAsksProvider(openRequests));
    final sampled = ref.watch(sellerAsksProvider(openSamples));
    final rows = asked.valueOrNull ?? const <Json>[];
    final samples = sampled.valueOrNull ?? const <Json>[];
    // A sample asked for together with the product is said on that card.
    Json? sampleOf(Json row) => samples
        .where(
          (one) =>
              _who(one)['handle'] == _who(row)['handle'] &&
              (one['listing'] as Json?)?['id'] ==
                  (row['listing'] as Json?)?['id'],
        )
        .firstOrNull;
    final alone = <Json>[
      for (final one in samples)
        if (!rows.any((row) => sampleOf(row)?['id'] == one['id'])) one,
    ];
    if (rows.isEmpty && alone.isEmpty) {
      if (widget.quiet) return const SizedBox.shrink();
      if (asked.hasError) {
        return MvError(
          asked.error!,
          onRetry: () => ref.invalidate(sellerAsksProvider(openRequests)),
        );
      }
      if (!asked.hasValue || !sampled.hasValue && !sampled.hasError) {
        return const MvWait(height: 180);
      }
      return SlCard(
        children: <Widget>[
          SlNothing(
            context.mv('s.req.none'),
            hint: context.mv('s.req.noneHint'),
          ),
        ],
      );
    }
    return MvColumn(
      gap: slGap,
      children: <Widget>[
        for (final row in rows) _request(context, row, sampleOf(row)),
        for (final row in alone) _sample(context, row),
      ],
    );
  }

  Widget _head(BuildContext context, Json row, String title, String line) {
    final who = _who(row);
    final note = '${row['note'] ?? ''}'.trim();
    return MvColumn(
      gap: 8,
      children: <Widget>[
        Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            SlPicture(
              name: '${who['name'] ?? ''}',
              url: who['avatar_url'] as String?,
              niche: (who['niches'] as List<dynamic>?)?.firstOrNull as String?,
              size: 54,
            ),
            const SizedBox(width: 11),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: <Widget>[
                  Text(title, style: slStrong),
                  Text(line, style: slHint),
                ],
              ),
            ),
          ],
        ),
        if (note.isNotEmpty) Text('“$note”', style: slText),
      ],
    );
  }

  Widget _buttons(
    BuildContext context, {
    required String no,
    required String yes,
    required String yesWords,
  }) => Row(
    children: <Widget>[
      Expanded(
        child: SlButton(
          context.mv('s.req.no'),
          big: true,
          busy: _busy == no,
          onPressed: () => unawaited(_answer(no, const <String, dynamic>{})),
        ),
      ),
      const SizedBox(width: 8),
      Expanded(
        child: SlButton.main(
          yesWords,
          big: true,
          busy: _busy == yes,
          onPressed: () => unawaited(_answer(yes, const <String, dynamic>{})),
        ),
      ),
    ],
  );

  Widget _request(BuildContext context, Json row, Json? sample) {
    final who = _who(row);
    final known = knownAbout(context, who);
    final per = (row['per_delivered_paisa'] as num?)?.toInt() ?? 0;
    final place = sample?['district'] as String?;
    final cost = <String>[
      if (per > 0)
        context.mv('s.req.earns', <String, Object?>{
          'name': _first(who),
          'sum': context.taka(per),
        }),
      if (sample != null)
        context.mv(
          place == null ? 's.req.sampleNoPlace' : 's.req.sample',
          <String, Object?>{'place': place},
        ),
    ].join(' ');
    return SlCard(
      key: ValueKey<String>('request-${row['id']}'),
      strong: true,
      children: <Widget>[
        _head(
          context,
          row,
          context.mv('s.req.wants', <String, Object?>{
            'name': _first(who),
            'thing': thingOf(context, row['listing']),
          }),
          known.isEmpty ? context.mv('s.req.new') : known.join(', '),
        ),
        if (cost.isNotEmpty) Text(cost, style: slText),
        if (who['handle'] != null)
          SlLink(
            context.mv('s.req.page'),
            onPressed: () => openCreator(context, who['handle'] as String),
          ),
        _buttons(
          context,
          no: 'applications/${row['id']}/decline',
          yes: 'applications/${row['id']}/approve',
          yesWords: context.mv('s.req.yes'),
        ),
      ],
    );
  }

  Widget _sample(BuildContext context, Json row) {
    final place = row['district'] as String?;
    return SlCard(
      key: ValueKey<String>('sample-${row['id']}'),
      strong: true,
      children: <Widget>[
        _head(
          context,
          row,
          context.mv('s.req.wantsSample', <String, Object?>{
            'name': _first(_who(row)),
            'thing': thingOf(context, row['listing']),
          }),
          context.mv(
            place == null ? 's.req.sampleFree' : 's.req.sampleTo',
            <String, Object?>{'place': place},
          ),
        ),
        _buttons(
          context,
          no: 'sample-requests/${row['id']}/decline',
          yes: 'sample-requests/${row['id']}/approve',
          yesWords: context.mv('s.req.send'),
        ),
      ],
    );
  }
}

/// "This order came from me": the shop looks and decides.
class _Claims extends ConsumerStatefulWidget {
  const _Claims();

  @override
  ConsumerState<_Claims> createState() => _ClaimsState();
}

class _ClaimsState extends ConsumerState<_Claims> {
  String? _busy;

  Future<void> _decide(String id, {required bool approve}) async {
    setState(() => _busy = id);
    try {
      await ref
          .read(earningsRepositoryProvider)
          .decideClaim(id, approve: approve);
      ref.invalidate(sellerAsksProvider(openClaims));
    } on Object catch (error) {
      if (mounted) showNotDone(context, error);
    } finally {
      if (mounted) setState(() => _busy = null);
    }
  }

  @override
  Widget build(BuildContext context) {
    final rows =
        ref.watch(sellerAsksProvider(openClaims)).valueOrNull ?? const <Json>[];
    if (rows.isEmpty) return const SizedBox.shrink();
    return SlCard(
      key: const ValueKey<String>('claims'),
      title: context.mv('s.claim.title'),
      children: <Widget>[
        Text(context.mv('s.claim.hint'), style: slHint),
        SlRows(
          children: <Widget>[
            for (final row in rows)
              MvColumn(
                gap: 8,
                children: <Widget>[
                  Text('${row['order_number'] ?? ''}', style: slStrong),
                  Text(
                    <String>[
                      if (row['creator_handle'] != null)
                        '@${row['creator_handle']}',
                      if (row['note'] != null) '${row['note']}',
                    ].join(', '),
                    style: slHint,
                  ),
                  Row(
                    children: <Widget>[
                      Expanded(
                        child: SlButton(
                          context.mv('s.claim.no'),
                          onPressed: _busy != null
                              ? null
                              : () => unawaited(
                                  _decide('${row['id']}', approve: false),
                                ),
                        ),
                      ),
                      const SizedBox(width: 8),
                      Expanded(
                        child: SlButton.main(
                          context.mv('s.claim.yes'),
                          busy: _busy == row['id'],
                          onPressed: () =>
                              unawaited(_decide('${row['id']}', approve: true)),
                        ),
                      ),
                    ],
                  ),
                ],
              ),
          ],
        ),
      ],
    );
  }
}

/// The invites the shop sent and what became of them.
class _Invites extends ConsumerWidget {
  const _Invites();

  Future<void> _takeBack(BuildContext context, WidgetRef ref, String id) async {
    try {
      await ref.read(apiClientProvider).post('/market/invites/$id/withdraw');
      ref.invalidate(sellerAsksProvider('invites'));
    } on Object catch (error) {
      if (context.mounted) showNotDone(context, error);
    }
  }

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final answer = ref.watch(sellerAsksProvider('invites'));
    final rows = answer.valueOrNull ?? const <Json>[];
    if (rows.isEmpty) return const SizedBox.shrink();
    return SlCard(
      key: const ValueKey<String>('invites-sent'),
      title: context.mv('s.inv.title'),
      children: <Widget>[
        SlRows(
          children: <Widget>[
            for (final row in rows)
              () {
                final who = _who(row);
                final state = row['state'] as String? ?? 'PENDING';
                final terms = row['terms'] as Json?;
                final sent = DateTime.tryParse('${row['created_at'] ?? ''}');
                return MvColumn(
                  gap: 6,
                  children: <Widget>[
                    SlLine(
                      lead: SlPicture(
                        name: '${who['name'] ?? ''}',
                        url: who['avatar_url'] as String?,
                      ),
                      title: '${who['name'] ?? ''}',
                      sub: <String>[
                        thingOf(context, row['listing']),
                        if (terms != null) context.digits(rateLabel(terms)),
                        if (sent != null) context.shortDate(sent),
                      ].join(', '),
                      onTap: who['handle'] == null
                          ? null
                          : () => openCreator(context, who['handle'] as String),
                    ),
                    Wrap(
                      spacing: 14,
                      crossAxisAlignment: WrapCrossAlignment.center,
                      children: <Widget>[
                        SlPill(
                          context.maybe('s.inv.$state') ?? state,
                          tone: switch (state) {
                            'PENDING' => SlPillTone.wait,
                            'ACCEPTED' => SlPillTone.good,
                            _ => SlPillTone.plain,
                          },
                        ),
                        if (state == 'PENDING')
                          SlLink(
                            context.mv('s.inv.takeBack'),
                            onPressed: () => unawaited(
                              _takeBack(context, ref, '${row['id']}'),
                            ),
                          ),
                      ],
                    ),
                  ],
                );
              }(),
          ],
        ),
      ],
    );
  }
}

/// Samples the shop sent, each a zero-price order, and the ones it said no to.
class _Samples extends ConsumerWidget {
  const _Samples();

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final rows = <Json>[
      for (final row
          in ref.watch(sellerAsksProvider('sample-requests')).valueOrNull ??
              const <Json>[])
        if (row['state'] != 'PENDING') row,
    ];
    if (rows.isEmpty) return const SizedBox.shrink();
    return SlCard(
      key: const ValueKey<String>('samples'),
      title: context.mv('s.req.samples'),
      children: <Widget>[
        SlRows(
          children: <Widget>[
            for (final row in rows)
              SlLine(
                title: '${_who(row)['name'] ?? ''}',
                sub: <String>[
                  thingOf(context, row['listing']),
                  if (row['order_number'] != null)
                    context.mv('s.req.order', <String, Object?>{
                      'number': context.digits(row['order_number']),
                    })
                  else
                    context.mv(
                      's.inv.${row['state'] == 'APPROVED' ? 'ACCEPTED' : row['state']}',
                    ),
                ].join(', '),
                onTap: row['order_id'] == null
                    ? null
                    : () => unawaited(
                        openSeller<void>(
                          context,
                          OrderDetailScreen(orderId: '${row['order_id']}'),
                        ),
                      ),
              ),
          ],
        ),
      ],
    );
  }
}
