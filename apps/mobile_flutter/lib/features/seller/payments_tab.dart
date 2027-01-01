import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../app/providers.dart';
import '../../data/market/market_v2.dart' show inDhaka;
import '../../data/market/market_v2_api.dart' show sellerCountsProvider;
import '../../data/market/money.dart'
    show FeeInvoice, feeInvoicesProvider, paidLine;
import '../../data/seller/payments.dart';
import '../billing/plans_card.dart' show FeeChangeBanner;
import '../market_v2/mv_ui.dart';
import 'chats_screen.dart';
import 'pay_screen.dart';
import 'plans_page.dart';
import 'seller_go.dart';
import 'seller_ui.dart';

/// Payments (`PhonePayments`): what creators are owed, what was paid, the ecomsbd bills and
/// what went wrong. The number to pay to shows only on the page that pays.
class SellerPaymentsTab extends ConsumerWidget {
  const SellerPaymentsTab({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final may =
        ref.watch(authControllerProvider).profile?.can('market.money') ?? false;
    final part = ref.watch(payPartProvider) ?? 'due';
    final answer = may ? ref.watch(sellerPaymentsProvider) : null;
    final data = answer?.valueOrNull;
    final numbers = <String, int>{
      'due': data?.toPay.length ?? 0,
      'bills': data?.billMonth != null && data?.billState == 'OPEN' ? 1 : 0,
      'problems': data?.problems.length ?? 0,
    };
    return SellerTabBody(
      key: const ValueKey<String>('seller-payments'),
      onRefresh: () async {
        ref
          ..invalidate(sellerPaymentsProvider)
          ..invalidate(sellerCountsProvider)
          ..invalidate(feeInvoicesProvider)
          ..invalidate(_sentProvider);
        if (may) await ref.read(sellerPaymentsProvider.future);
      },
      top: SlTabs(
        at: part,
        onTap: (key) => ref.read(payPartProvider.notifier).state = key,
        tabs: <(String, String)>[
          for (final key in const <String>['due', 'sent', 'bills', 'problems'])
            // "Problems" takes a place only when there is one, or when it is open.
            if (key != 'problems' || numbers[key]! > 0 || part == key)
              (
                key,
                '${context.mv('s.pay.tab.$key')}'
                    '${(numbers[key] ?? 0) > 0 ? ' (${context.digits(numbers[key])})' : ''}',
              ),
        ],
      ),
      children: <Widget>[
        if (!may)
          SlCard(children: <Widget>[SlNothing(context.mv('s.pay.owner'))])
        else if (data == null && (answer?.hasError ?? false))
          MvError(
            answer!.error!,
            onRetry: () => ref.invalidate(sellerPaymentsProvider),
          )
        else if (data == null) ...const <Widget>[
          MvWait(height: 132),
          MvWait(height: 300),
        ] else
          ...switch (part) {
            'sent' => <Widget>[_Weeks(data.paid), const _Sent()],
            'bills' => <Widget>[const _Bills()],
            'problems' => <Widget>[
              if (data.problems.isEmpty)
                SlCard(
                  children: <Widget>[
                    SlNothing(
                      context.mv('s.pay.noProblems'),
                      hint: context.mv('s.pay.noProblemsHint'),
                    ),
                  ],
                )
              else
                _PayList(data.problems),
            ],
            _ => _due(context, data),
          },
      ],
    );
  }

  List<Widget> _due(BuildContext context, SellerPayments data) {
    final block = blockedBy(data);
    final rows = <PayRow>[...data.problems, ...data.toPay];
    return <Widget>[
      const FeeChangeBanner(),
      _Owed(data),
      if (block != null)
        SlNote(
          blockWords(block, paySay(context)),
          key: const ValueKey<String>('pay-blocked'),
          tone: SlNoteTone.bad,
        ),
      if (rows.isNotEmpty) _PayList(rows),
      _BillCard(data),
    ];
  }
}

PaySay paySay(BuildContext context) =>
    PaySay(t: context.mv, money: context.taka, day: context.shortDate);

/// For what: delivered orders of a week, or a part of a job.
String payWhat(BuildContext context, PayRow row) => row.week
    ? context.mv('s.pay.orders', <String, Object?>{'n': row.orders})
    : context.mv(
        row.part == 'ADVANCE' || row.part == 'FINAL'
            ? 's.pay.job.${row.part}'
            : 's.pay.job.other',
        <String, Object?>{'title': context.jobTitle(row.title ?? '')},
      );

/// The navy card: all that creators are owed, late and not yet due.
class _Owed extends StatelessWidget {
  const _Owed(this.data);

  final SellerPayments data;

  @override
  Widget build(BuildContext context) {
    final due = data.toPay.where((row) => row.daysLate <= 0).toList();
    final days = <String>{
      for (final row in due)
        if (row.dueAt != null) context.shortDate(row.dueAt!),
    };
    return SlNavy(
      key: const ValueKey<String>('owed'),
      children: <Widget>[
        Text(context.mv('s.pay.owe'), style: SlNavy.soft),
        Text(context.taka(data.owedPaisa), style: SlNavy.sum),
        if (data.late.count > 0)
          SlSum(
            context.mv('s.pay.late', <String, Object?>{
              'n': data.late.daysLate,
            }),
            context.taka(data.late.amountPaisa),
            navy: true,
            nameColor: const Color(0xFFFFB59A),
          ),
        if (data.due.count > 0 && data.due.dueAt != null)
          SlSum(
            context.mv(
              days.length <= 1 ? 's.pay.dueOn' : 's.pay.dueLater',
              <String, Object?>{'day': context.shortDate(data.due.dueAt!)},
            ),
            context.taka(data.due.amountPaisa),
            navy: true,
          ),
        if (data.owedPaisa == 0 && data.nextListAt != null)
          Text(
            context.mv('s.pay.on.none', <String, Object?>{
              'day': context.shortDate(data.nextListAt!),
            }),
            style: SlNavy.soft,
          ),
        if (data.heldPaisa > 0) ...<Widget>[
          SlSum(
            context.mv('s.pay.is.held'),
            context.taka(data.heldPaisa),
            navy: true,
          ),
          Text(context.mv('s.pay.on.held'), style: SlNavy.soft),
        ],
      ],
    );
  }
}

/// Who to pay, late first; the first one has the strong button.
class _PayList extends StatelessWidget {
  const _PayList(this.rows);

  final List<PayRow> rows;

  @override
  Widget build(BuildContext context) {
    final main =
        rows.where((row) => row.answerBy != null).firstOrNull ??
        rows.where((row) => payState(row) == PayState.late).firstOrNull ??
        rows
            .where((row) => row.state == 'DUE' && row.payKind != null)
            .firstOrNull;
    return SlCard(
      key: const ValueKey<String>('pay-list'),
      children: <Widget>[
        SlRows(
          children: <Widget>[
            for (final row in rows)
              () {
                final state = payState(row);
                final late = row.daysLate > 0;
                final when = switch (state) {
                  PayState.refused => context.mv('s.pay.p.refused'),
                  _ when late => context.mv('s.pay.late', <String, Object?>{
                    'n': row.daysLate,
                  }),
                  PayState.noNumber => context.mv('s.pay.noNumber'),
                  _ =>
                    row.dueAt == null
                        ? ''
                        : context.mv('s.pay.dueOn', <String, Object?>{
                            'day': context.shortDate(row.dueAt!),
                          }),
                };
                void open() => unawaited(
                  openSeller<void>(context, PayScreen(paymentId: row.id)),
                );
                return SlLine(
                  key: ValueKey<String>('pay-${row.id}'),
                  lead: SlPicture(name: row.name, url: row.photo),
                  title: row.name,
                  sub: <String>[
                    if (row.payKind != null)
                      context.mv('s.pay.method.${row.payKind}'),
                    when,
                  ].where((part) => part.isNotEmpty).join(', '),
                  subColor: late || state == PayState.refused ? badInk : null,
                  sum: context.taka(row.amountPaisa),
                  action: state == PayState.noNumber && row.handle != null
                      ? SlButton(
                          context.mv('s.pay.ask'),
                          onPressed: () => openChatWith(context, row.handle!),
                        )
                      : SlButton(
                          context.mv(
                            row.state == 'DUE'
                                ? 's.pay.pay'
                                : row.answerBy != null
                                ? 's.need.PROBLEM.go'
                                : 's.pay.see',
                          ),
                          tone: row == main ? SlTone.main : SlTone.plain,
                          onPressed: open,
                        ),
                );
              }(),
          ],
        ),
      ],
    );
  }
}

/// The ecomsbd bill that waits, or the month that still runs, and the way to a lower fee.
class _BillCard extends ConsumerWidget {
  const _BillCard(this.data);

  final SellerPayments data;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final open = data.billMonth != null;
    final month = open ? data.billMonth! : data.runningMonth ?? '';
    final late = open && data.billState == 'OPEN' && data.billDaysLate > 0;
    String day(DateTime? at) => at == null ? '' : context.shortDate(at);
    final line = !open
        ? data.runningPaisa > 0
              ? context.mv('s.bill.soFar', <String, Object?>{
                  'day': day(data.runningComesAt),
                  'n': data.runningDueDays,
                })
              : context.mv('s.bill.none')
        : data.billState == 'SUBMITTED'
        ? context.mv('s.bill.checking')
        : late
        ? context.mv('s.bill.late', <String, Object?>{'n': data.billDaysLate})
        : context.mv('s.bill.due', <String, Object?>{
            'day': day(data.billDueAt),
          });
    return SlCard(
      key: const ValueKey<String>('ecomsbd-bill'),
      children: <Widget>[
        SlLine(
          title: context.mv('s.bill.of', <String, Object?>{
            'month': context.month(month),
          }),
          sub: line,
          subColor: late ? badInk : null,
          sum: context.taka(open ? data.billPaisa : data.runningPaisa),
          onTap: open
              ? () => ref.read(payPartProvider.notifier).state = 'bills'
              : null,
        ),
        const Divider(height: 1, color: slLine),
        if (data.feeBps > 0)
          Text(
            context.mv('s.bill.rate', <String, Object?>{
              'rate': context.percent(data.feeBps),
              'plan': planName(context, data.plan),
            }),
            style: slText,
          ),
        SlLink(
          context.mv('s.bill.cheaper'),
          key: const ValueKey<String>('open-plans'),
          onPressed: () =>
              unawaited(openSeller<void>(context, const PlansPage())),
        ),
      ],
    );
  }
}

/// What was marked as paid in each of the last twelve weeks: bars of one colour, the
/// weeks of another month lighter, the sums in words above.
class _Weeks extends StatelessWidget {
  const _Weeks(this.paid);

  final PaidWeeks paid;

  @override
  Widget build(BuildContext context) {
    final most = paid.weeks.fold(0, (top, sum) => sum > top ? sum : top);
    final month = inDhaka(DateTime.now());
    return SlCard(
      title: context.mv('s.pay.chart'),
      children: <Widget>[
        if (most == 0)
          SlNothing(context.mv('s.pay.noneSent'))
        else ...<Widget>[
          Wrap(
            spacing: 18,
            runSpacing: 4,
            children: <Widget>[
              _sum(
                context,
                paid.monthPaisa,
                context.mv('s.pay.inMonth', <String, Object?>{
                  'month': context
                      .month(
                        '${month.year}-${month.month.toString().padLeft(2, '0')}',
                      )
                      .split(' ')
                      .first,
                }),
              ),
              _sum(context, paid.totalPaisa, context.mv('s.pay.inWeeks')),
            ],
          ),
          Semantics(
            label: context.mv('s.pay.chart'),
            child: SizedBox(
              height: 96,
              child: Row(
                crossAxisAlignment: CrossAxisAlignment.end,
                children: <Widget>[
                  for (final (i, sum) in paid.weeks.indexed) ...<Widget>[
                    if (i > 0) const SizedBox(width: 4),
                    Expanded(
                      child: Container(
                        height: sum == 0 ? 2 : (92 * sum / most).clamp(4, 92),
                        decoration: BoxDecoration(
                          color: sum == 0 ? slLine : slMain,
                          borderRadius: const BorderRadius.vertical(
                            top: Radius.circular(4),
                          ),
                        ),
                      ),
                    ),
                  ],
                ],
              ),
            ),
          ),
        ],
      ],
    );
  }

  Widget _sum(BuildContext context, int paisa, String when) => Text.rich(
    TextSpan(
      children: <InlineSpan>[
        TextSpan(text: context.taka(paisa), style: slTitle),
        TextSpan(text: ' $when'),
      ],
    ),
    style: slHint,
  );
}

final _sentProvider =
    FutureProvider.autoDispose<({List<PayRow> rows, String? next})>(
      (ref) => ref.watch(sellerPayRepositoryProvider).sent(),
    );

/// Everything that was sent, the newest first.
class _Sent extends ConsumerStatefulWidget {
  const _Sent();

  @override
  ConsumerState<_Sent> createState() => _SentState();
}

class _SentState extends ConsumerState<_Sent> {
  final List<PayRow> _more = <PayRow>[];
  String? _next;
  String? _after;
  bool _busy = false;
  Object? _error;

  Future<void> _load(String cursor, String? start) async {
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final page = await ref
          .read(sellerPayRepositoryProvider)
          .sent(cursor: cursor);
      if (!mounted) return;
      setState(() {
        _more.addAll(page.rows);
        _next = page.next;
        _after = start;
      });
    } on Object catch (error) {
      if (mounted) setState(() => _error = error);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final first = ref.watch(_sentProvider);
    final page = first.valueOrNull;
    if (page == null) {
      return first.hasError
          ? MvError(first.error!, onRetry: () => ref.invalidate(_sentProvider))
          : const MvWait(height: 300);
    }
    // Older rows are kept only while they follow the first page that is shown.
    final follows = _after != null && _after == page.next;
    final rows = <PayRow>[...page.rows, if (follows) ..._more];
    final next = follows ? _next : page.next;
    if (rows.isEmpty) {
      return SlCard(
        children: <Widget>[
          SlNothing(
            context.mv('s.pay.nonePaid'),
            hint: context.mv('s.pay.nonePaidHint'),
          ),
        ],
      );
    }
    return SlCard(
      children: <Widget>[
        SlRows(
          children: <Widget>[
            for (final row in rows)
              MvColumn(
                gap: 6,
                children: <Widget>[
                  SlLine(
                    key: ValueKey<String>('sent-${row.id}'),
                    lead: SlPicture(name: row.name, url: row.photo),
                    title: row.name,
                    sub: <String>[
                      if (row.sentAt != null) context.shortDate(row.sentAt!),
                      if (row.trxRef != null) paidLine(row.trxRef!),
                    ].join(', '),
                    sum: context.taka(row.amountPaisa),
                    onTap: () => unawaited(
                      openSeller<void>(context, PayScreen(paymentId: row.id)),
                    ),
                  ),
                  Align(
                    alignment: AlignmentDirectional.centerStart,
                    child: SlPill(
                      context.mv(
                        switch (row.state) {
                          'GOT' =>
                            row.autoConfirmed ? 's.pay.p.auto' : 's.pay.p.got',
                          'SENT' => 's.pay.p.sent',
                          _ => 's.pay.p.refused',
                        },
                        <String, Object?>{'name': row.firstName},
                      ),
                      tone: switch (row.state) {
                        'GOT' => SlPillTone.good,
                        'SENT' => SlPillTone.wait,
                        _ => SlPillTone.bad,
                      },
                    ),
                  ),
                ],
              ),
          ],
        ),
        if (_error != null) MvError(_error!),
        if (next != null)
          SlButton(
            context.mv('s.ord.more'),
            big: true,
            busy: _busy,
            onPressed: () {
              if (!follows) _more.clear();
              unawaited(_load(next, page.next));
            },
          ),
      ],
    );
  }
}

/// The ecomsbd bills, month by month; an open one is paid on its own page.
class _Bills extends ConsumerWidget {
  const _Bills();

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final bills = ref.watch(feeInvoicesProvider);
    final rows = bills.valueOrNull;
    if (rows == null) {
      return bills.hasError
          ? MvError(
              bills.error!,
              onRetry: () => ref.invalidate(feeInvoicesProvider),
            )
          : const MvWait(height: 220);
    }
    if (rows.isEmpty) {
      return SlCard(
        children: <Widget>[
          SlNothing(
            context.mv('s.bill.empty'),
            hint: context.mv('s.bill.emptyHint'),
          ),
        ],
      );
    }
    return SlCard(
      children: <Widget>[
        SlRows(
          children: <Widget>[
            for (final FeeInvoice bill in rows)
              SlLine(
                key: ValueKey<String>('bill-${bill.id}'),
                title: context.mv('s.bill.of', <String, Object?>{
                  'month': context.month(bill.month),
                }),
                sub: bill.state == 'OPEN' && bill.dueAt != null
                    ? context.mv('s.bill.due', <String, Object?>{
                        'day': context.shortDate(bill.dueAt!),
                      })
                    : context.maybe('s.bill.is.${bill.state}') ?? '',
                sum: context.taka(bill.amountPaisa),
                action: bill.state == 'OPEN'
                    ? SlButton.main(
                        context.mv('s.pay.pay'),
                        onPressed: () => unawaited(
                          openSeller<void>(context, BillPayScreen(bill: bill)),
                        ),
                      )
                    : null,
              ),
          ],
        ),
      ],
    );
  }
}
