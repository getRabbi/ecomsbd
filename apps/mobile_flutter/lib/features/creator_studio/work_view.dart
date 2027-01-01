import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../data/hire/studio_work.dart';
import '../../data/hire/work.dart';
import '../../data/market/deals.dart';
import '../../l10n/app_strings.dart';
import '../hire/hire_screens.dart' show HireScreen;
import '../hire/opportunity_screens.dart' show OpportunityScreen;
import '../market_deals/contract_tile.dart' show ContractTiles;
import '../market_v2/mv_ui.dart';
import 'studio_deals.dart' show DealDetailScreen;
import 'studio_page.dart';

enum WorkTab { hires, applications, offers, links, finished, samples }

/// My work (Creator Studio final, `PhoneWork`): the running jobs on their five steps, then
/// what waits for a yes or a no; the other lists are tabs.
class WorkView extends ConsumerStatefulWidget {
  const WorkView({super.key, this.onNavigate});

  final ValueChanged<String>? onNavigate;

  @override
  ConsumerState<WorkView> createState() => _WorkViewState();
}

class _WorkViewState extends ConsumerState<WorkView> {
  WorkTab? _tab;

  void _reload() => ref
    ..invalidate(hireListProvider)
    ..invalidate(myBidsProvider)
    ..invalidate(contractsProvider)
    ..invalidate(dealRequestsProvider);

  void _find() => widget.onNavigate?.call('opportunities');

  @override
  Widget build(BuildContext context) {
    // Paid jobs exist here only once they are open for this Studio.
    final jobs = ref.watch(creatorHireProvider);
    final tabs = <WorkTab>[
      for (final tab in WorkTab.values)
        if (jobs || tab != WorkTab.hires) tab,
    ];
    final tab = _tab ?? (jobs ? WorkTab.hires : WorkTab.links);
    return MvSideScope(
      side: MvSide.creator,
      child: MvColumn(
        children: <Widget>[
          MvRail(
            gap: 8,
            children: <Widget>[
              for (final item in tabs)
                MvChip(
                  context.tr('wk.tab.${item.name}'),
                  key: ValueKey<String>('work-${item.name}'),
                  on: item == tab,
                  onTap: () => setState(() => _tab = item),
                ),
            ],
          ),
          switch (tab) {
            WorkTab.hires => _Hires(
              onFind: _find,
              onChanged: _reload,
              onSeeAll: () => setState(() => _tab = WorkTab.offers),
            ),
            WorkTab.offers => _Offers(jobs: jobs, onChanged: _reload),
            WorkTab.applications => _Applications(
              jobs: jobs,
              onFind: _find,
              onChanged: _reload,
            ),
            WorkTab.links => StudioInk(child: _Links(onFind: _find)),
            WorkTab.finished => _Finished(jobs: jobs),
            WorkTab.samples => const _Samples(),
          },
        ],
      ),
    );
  }
}

/// The three states of a list that is read from the API.
Widget _read<T>(
  AsyncValue<T> answer,
  VoidCallback again,
  Widget Function(T data) draw, {
  double height = 220,
}) {
  final data = answer.valueOrNull;
  if (data != null) return draw(data);
  return answer.hasError
      ? MvError(answer.error!, onRetry: again)
      : MvWait(height: height);
}

Widget _nothing(BuildContext context, String tab, {VoidCallback? onFind}) =>
    MvPanel(
      children: <Widget>[
        StudioNothing(
          context.tr('wk.none.$tab'),
          hint: context.tr('wk.none.${tab}Hint'),
          action: onFind == null
              ? null
              : MvButton.main(context.tr('wk.find'), onPressed: onFind),
        ),
      ],
    );

class _Hires extends ConsumerWidget {
  const _Hires({
    required this.onFind,
    required this.onChanged,
    required this.onSeeAll,
  });

  final VoidCallback onFind;
  final VoidCallback onChanged;
  final VoidCallback onSeeAll;

  @override
  Widget build(BuildContext context, WidgetRef ref) => MvColumn(
    children: <Widget>[
      _read(
        ref.watch(hireListProvider),
        () => ref.invalidate(hireListProvider),
        (hires) {
          final running = sortHires(hires, DateTime.now()).running;
          return running.isEmpty
              ? _nothing(context, 'hires', onFind: onFind)
              : MvColumn(
                  children: <Widget>[
                    for (final hire in running)
                      HireCard(
                        hire,
                        key: ValueKey<String>('work-${hire.id}'),
                        onChanged: onChanged,
                      ),
                  ],
                );
        },
      ),
      _Offers(jobs: true, onChanged: onChanged, few: 3, onSeeAll: onSeeAll),
    ],
  );
}

/// The sentence about what is next, with its day.
String workLine(BuildContext context, HireRow hire, DateTime now) {
  final next = workNow(hire, now);
  final due = next.due;
  final date = due == null ? '' : context.dueDate(due, dueDay(due, now));
  final line = context.mv('wk.l.${next.line}', <String, Object?>{
    'who': hire.counterpart,
    'date': date,
  });
  final hours = (hire.json['review_hours'] as num?)?.toInt();
  return <String>[
    line,
    if (next.line == 'watching' && due != null)
      context.mv('wk.l.expected', <String, Object?>{'date': date}),
    if ((next.line == 'draft' || next.line == 'draftLate') && hours != null)
      context.mv('wk.l.answer', <String, Object?>{'n': hours}),
  ].join(' ');
}

/// Who and what. A direct hire without a name of its own is already named by its format.
String _format(BuildContext context, HireRow hire) => <String>[
  hire.counterpart,
  if (hire.format.isNotEmpty &&
      !hire.title.startsWith(context.format(hire.format)))
    context.format(hire.format),
].where((part) => part.isNotEmpty).join(', ');

/// A running job: what it is, its five steps, what is due, and the one thing to do.
class HireCard extends ConsumerWidget {
  const HireCard(this.hire, {required this.onChanged, super.key});

  final HireRow hire;
  final VoidCallback onChanged;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final now = DateTime.now();
    final next = workNow(hire, now);
    final at = workAt(hire.state) ?? 0;
    final step = workSteps[at.clamp(0, workSteps.length - 1)];
    final name = step == 'post' && hire.format == 'UGC_ASSET' ? 'files' : step;
    final where = context.mv('wk.at', <String, Object?>{
      'n': (at + 1).clamp(1, workSteps.length),
    });
    Future<void> open() async {
      await openMv<void>(context, HireScreen(hireId: hire.id));
      onChanged();
    }

    final label = context.tr('wk.do.${next.act}');
    return MvPanel(
      children: <Widget>[
        _JobTop(hire),
        MvColumn(
          gap: 7,
          children: <Widget>[
            StepBars(
              of: workSteps.length,
              done: at,
              now: at,
              label: '$where: ${context.tr('wk.step.$name')}',
            ),
            Text.rich(
              TextSpan(
                children: <InlineSpan>[
                  TextSpan(
                    text: '${context.tr('wk.step.$name')} ',
                    style: mvStrong,
                  ),
                  TextSpan(text: '$where. ${workLine(context, hire, now)}'),
                ],
              ),
              style: mvSoft,
            ),
          ],
        ),
        if (next.mine)
          MvButton.main(
            label,
            key: ValueKey<String>('do-${hire.id}'),
            onPressed: () => unawaited(open()),
          )
        else
          MvButton(
            label,
            key: ValueKey<String>('do-${hire.id}'),
            onPressed: () => unawaited(open()),
          ),
      ],
    );
  }
}

class _JobTop extends StatelessWidget {
  const _JobTop(this.hire);

  final HireRow hire;

  @override
  Widget build(BuildContext context) {
    final hint = hire.protection == 'COMMISSION_ONLY'
        ? 'order'
        : hire.terms['model'] == 'FLAT'
        ? 'live'
        : 'most';
    return MvColumn(
      gap: 8,
      children: <Widget>[
        MvLine(
          lead: MvThumb(name: hire.title, url: null, size: 48),
          title: hire.title,
          sub: _format(context, hire),
        ),
        if (hire.netMaxPaisa > 0)
          Wrap(
            spacing: 8,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: <Widget>[
              Text(context.taka(hire.netMaxPaisa), style: mvPrice),
              Text(context.tr('wk.pay.$hint'), style: mvSoft),
            ],
          ),
      ],
    );
  }
}

/// Invites, offers for paid work and new prices: what waits for a yes or a no.
class _Offers extends ConsumerWidget {
  const _Offers({
    required this.jobs,
    required this.onChanged,
    this.few,
    this.onSeeAll,
  });

  final bool jobs;
  final VoidCallback onChanged;

  /// On the first tab: this many, and nothing at all while there is none.
  final int? few;
  final VoidCallback? onSeeAll;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final hires = jobs
        ? ref.watch(hireListProvider)
        : const AsyncData<List<HireRow>>(<HireRow>[]);
    final bids = jobs
        ? ref.watch(myBidsProvider)
        : const AsyncData<List<Json>>(<Json>[]);
    final invites = ref.watch(dealRequestsProvider('invites'));
    final waiting = !invites.hasValue && !invites.hasError;
    final cards = <Widget>[
      for (final hire
          in hires.valueOrNull?.where((row) => row.state == 'OFFERED') ??
              const <HireRow>[])
        _HireOffer(hire, onChanged: onChanged),
      for (final bid
          in bids.valueOrNull?.where((row) => row['state'] == 'COUNTERED') ??
              const <Json>[])
        _Counter(bid),
      for (final invite
          in invites.valueOrNull?.where((row) => row.state == 'PENDING') ??
              const <DealRequest>[])
        _Invite(invite, onChanged: onChanged),
    ];
    final max = few;
    if (cards.isEmpty) {
      if (max != null) return const SizedBox.shrink();
      if (invites.hasError) {
        return MvError(invites.error!, onRetry: onChanged);
      }
      return waiting ? const MvWait(height: 200) : _nothing(context, 'offers');
    }
    return MvPanel(
      key: const ValueKey<String>('work-offer-list'),
      gap: 6,
      children: <Widget>[
        MvHead(
          context.tr('wk.offers'),
          trailing: max != null && cards.length > max
              ? MvLink(context.tr('wk.seeAll'), onPressed: onSeeAll, end: true)
              : null,
        ),
        StudioRows(children: max == null ? cards : cards.take(max).toList()),
      ],
    );
  }
}

/// One offer: the words, "No thanks" (asked once more) and what a yes or a look does.
class _Answer extends StatefulWidget {
  const _Answer({
    required this.id,
    required this.top,
    required this.decline,
    required this.onChanged,
    this.main,
    this.note,
    this.look,
  });

  final String id;
  final Widget top;
  final Future<void> Function() decline;
  final VoidCallback onChanged;

  /// The yes: said in words, then done.
  final (String, Future<void> Function())? main;
  final String? note;

  /// Where to read the whole offer first.
  final (String, VoidCallback)? look;

  @override
  State<_Answer> createState() => _AnswerState();
}

class _AnswerState extends State<_Answer> {
  bool _sure = false;
  bool _busy = false;
  Object? _error;

  Future<void> _run(Future<void> Function() work) async {
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await work();
      widget.onChanged();
    } on Object catch (error) {
      if (mounted) setState(() => _error = error);
    } finally {
      if (mounted) {
        setState(() {
          _busy = false;
          _sure = false;
        });
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final look = widget.look;
    final main = widget.main;
    return MvColumn(
      gap: 10,
      children: <Widget>[
        widget.top,
        if (widget.note != null) Text(widget.note!, style: mvSoft),
        if (_error != null) MvError(_error!),
        if (_sure) ...<Widget>[
          Text(context.tr('wk.sure'), style: mvStrong),
          MvButtonRow(
            children: <Widget>[
              MvButton(
                context.tr('wk.sureNo'),
                key: ValueKey<String>('keep-${widget.id}'),
                onPressed: _busy ? null : () => setState(() => _sure = false),
              ),
              MvButton(
                context.tr('wk.sureYes'),
                key: ValueKey<String>('refuse-${widget.id}'),
                look: MvLook.dark,
                onPressed: _busy ? null : () => unawaited(_run(widget.decline)),
              ),
            ],
          ),
        ] else ...<Widget>[
          MvButtonRow(
            children: <Widget>[
              MvButton(
                context.tr('wk.no'),
                key: ValueKey<String>('no-${widget.id}'),
                onPressed: _busy ? null : () => setState(() => _sure = true),
              ),
              if (main != null)
                MvButton.main(
                  main.$1,
                  key: ValueKey<String>('yes-${widget.id}'),
                  onPressed: _busy ? null : () => unawaited(_run(main.$2)),
                )
              else if (look != null)
                MvButton.main(
                  look.$1,
                  key: ValueKey<String>('look-${widget.id}'),
                  onPressed: look.$2,
                ),
            ],
          ),
          if (main != null && look != null) MvLink(look.$1, onPressed: look.$2),
        ],
      ],
    );
  }
}

class _HireOffer extends ConsumerWidget {
  const _HireOffer(this.hire, {required this.onChanged});

  final HireRow hire;
  final VoidCallback onChanged;

  @override
  Widget build(BuildContext context, WidgetRef ref) => _Answer(
    id: hire.id,
    top: _JobTop(hire),
    note: workLine(context, hire, DateTime.now()),
    onChanged: onChanged,
    decline: () async {
      await ref.read(hireWorkRepositoryProvider).hireStep(hire.id, 'decline');
    },
    look: (
      context.tr('wk.do.offer'),
      () => unawaited(
        openMv<void>(
          context,
          HireScreen(hireId: hire.id),
        ).then((_) => onChanged()),
      ),
    ),
  );
}

class _Invite extends ConsumerWidget {
  const _Invite(this.invite, {required this.onChanged});

  final DealRequest invite;
  final VoidCallback onChanged;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final repo = ref.read(dealsRepositoryProvider);
    final title = invite.title(bangla: context.bangla);
    final each = invite.perDeliveredPaisa;
    final deal = invite.deal;
    return _Answer(
      id: invite.id,
      top: MvLine(
        lead: MvThumb(name: title, url: deal?.posterUrl, size: 48),
        title: title,
        sub: <String>[
          if (invite.counterpart.name.isNotEmpty) invite.counterpart.name,
          if (each != null)
            context.mv('wk.perOrder', <String, Object?>{
              'amount': context.taka(each),
            })
          else if (invite.terms != null)
            context.digits(rateLabel(invite.terms)),
        ].join(' · '),
      ),
      note: invite.dealFull ? context.tr('wk.full') : null,
      onChanged: onChanged,
      decline: () => repo.declineInvite(invite.id),
      main: invite.dealFull
          ? null
          : (
              context.tr('wk.accept'),
              () async {
                await repo.acceptInvite(invite.id);
              },
            ),
      look: deal == null
          ? null
          : (
              context.tr('wk.seeDeal'),
              () => unawaited(
                openMv<void>(context, DealDetailScreen(deal: deal)),
              ),
            ),
    );
  }
}

String _bidTitle(BuildContext context, Json bid) =>
    '${bid['title'] ?? ''}'.isEmpty
    ? context.tr('wk.seeCampaign')
    : '${bid['title']}';

/// A new price from the brand: read and answered on the campaign's page.
class _Counter extends StatelessWidget {
  const _Counter(this.bid);

  final Json bid;

  @override
  Widget build(BuildContext context) => MvLine(
    lead: const MvMark(Icons.campaign_outlined),
    title: _bidTitle(context, bid),
    sub: context.tr('wk.countered'),
    action: MvButton(
      context.tr('wk.do.offer'),
      key: ValueKey<String>('counter-${bid['id']}'),
      onPressed: () => unawaited(
        openMv<void>(
          context,
          OpportunityScreen(campaignId: '${bid['campaign_id']}'),
        ),
      ),
    ),
  );
}

class _Applications extends ConsumerWidget {
  const _Applications({
    required this.jobs,
    required this.onFind,
    required this.onChanged,
  });

  final bool jobs;
  final VoidCallback onFind;
  final VoidCallback onChanged;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final bids = !jobs
        ? const <Json>[]
        : <Json>[
            for (final bid
                in ref.watch(myBidsProvider).valueOrNull ?? const <Json>[])
              if (openBids.contains(bid['state']) &&
                  bid['state'] != 'COUNTERED')
                bid,
          ];
    return _read(ref.watch(dealRequestsProvider('applications')), onChanged, (
      all,
    ) {
      final asked = all.where((row) => row.state == 'PENDING').toList();
      if (asked.isEmpty && bids.isEmpty) {
        return _nothing(context, 'applications', onFind: onFind);
      }
      return MvPanel(
        children: <Widget>[
          StudioRows(
            children: <Widget>[
              for (final bid in bids)
                MvLine(
                  lead: const MvMark(Icons.campaign_outlined),
                  title: _bidTitle(context, bid),
                  sub: context.tr(
                    bid['state'] == 'SHORTLISTED'
                        ? 'wk.shortlisted'
                        : 'wk.waiting',
                  ),
                  onTap: () => unawaited(
                    openMv<void>(
                      context,
                      OpportunityScreen(campaignId: '${bid['campaign_id']}'),
                    ),
                  ),
                ),
              for (final row in asked)
                MvLine(
                  lead: MvThumb(
                    name: row.title(bangla: context.bangla),
                    url: row.deal?.posterUrl,
                    size: 48,
                  ),
                  title: row.title(bangla: context.bangla),
                  sub: <String>[
                    if (row.counterpart.name.isNotEmpty) row.counterpart.name,
                    context.tr('wk.waiting'),
                  ].join(' · '),
                ),
            ],
          ),
        ],
      );
    });
  }
}

class _Links extends ConsumerWidget {
  const _Links({required this.onFind});

  final VoidCallback onFind;

  @override
  Widget build(BuildContext context, WidgetRef ref) => _read(
    ref.watch(contractsProvider),
    () => ref.invalidate(contractsProvider),
    (all) {
      final running = all.where((row) => row.status != 'ENDED').toList();
      return running.isEmpty
          ? _nothing(context, 'links', onFind: onFind)
          : ContractTiles(contracts: running, side: 'CREATOR');
    },
  );
}

class _Finished extends ConsumerWidget {
  const _Finished({required this.jobs});

  final bool jobs;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final hires = !jobs
        ? const <HireRow>[]
        : sortHires(
            ref.watch(hireListProvider).valueOrNull ?? const <HireRow>[],
            DateTime.now(),
          ).ended;
    return _read(
      ref.watch(contractsProvider),
      () => ref.invalidate(contractsProvider),
      (all) {
        final ended = all.where((row) => row.status == 'ENDED').toList();
        if (ended.isEmpty && hires.isEmpty) {
          return _nothing(context, 'finished');
        }
        return MvColumn(
          children: <Widget>[
            if (hires.isNotEmpty)
              MvPanel(
                children: <Widget>[
                  StudioRows(
                    children: <Widget>[
                      for (final hire in hires)
                        MvLine(
                          lead: MvThumb(name: hire.title, url: null, size: 48),
                          title: hire.title,
                          sub: <String>[
                            hire.counterpart,
                            context.tr('wk.ended.${hire.state}'),
                          ].where((part) => part.isNotEmpty).join(' · '),
                          onTap: () => unawaited(
                            openMv<void>(context, HireScreen(hireId: hire.id)),
                          ),
                        ),
                    ],
                  ),
                ],
              ),
            if (ended.isNotEmpty)
              ContractTiles(contracts: ended, side: 'CREATOR'),
          ],
        );
      },
    );
  }
}

class _Samples extends ConsumerWidget {
  const _Samples();

  @override
  Widget build(BuildContext context, WidgetRef ref) => _read(
    ref.watch(dealRequestsProvider('sample-requests')),
    () => ref.invalidate(dealRequestsProvider('sample-requests')),
    (rows) => rows.isEmpty
        ? _nothing(context, 'samples')
        : MvPanel(
            children: <Widget>[
              StudioRows(
                children: <Widget>[
                  for (final row in rows)
                    MvLine(
                      lead: MvThumb(
                        name: row.title(bangla: context.bangla),
                        url: row.deal?.posterUrl,
                        size: 48,
                      ),
                      title: row.title(bangla: context.bangla),
                      sub: <String>[
                        if (row.counterpart.name.isNotEmpty)
                          row.counterpart.name,
                        context.maybe('wk.sample.${row.state}') ?? '',
                      ].where((part) => part.isNotEmpty).join(' · '),
                    ),
                ],
              ),
            ],
          ),
  );
}
