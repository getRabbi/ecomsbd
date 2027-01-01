import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../app/providers.dart';
import '../../core/photo.dart';
import '../../data/market/market_v2.dart';
import '../../data/market/market_v2_api.dart' show sellerCountsProvider;
import '../../data/market/money.dart';
import '../../data/seller/home.dart' show sellerFirstProvider;
import '../../data/seller/payments.dart';
import '../../l10n/app_strings.dart';
import '../hire/hire_page.dart' show errorText;
import '../hire/hire_screens.dart' show HireScreen;
import '../market_v2/mv_ui.dart';
import 'chats_screen.dart';
import 'payments_tab.dart' show paySay, payWhat;
import 'seller_ui.dart';

/// One payment (`PhonePay`): its two steps while it waits, what happens next once it was
/// sent, what came of it.
class PayScreen extends ConsumerStatefulWidget {
  const PayScreen({required this.paymentId, super.key});

  final String paymentId;

  @override
  ConsumerState<PayScreen> createState() => _PayScreenState();
}

class _PayScreenState extends ConsumerState<PayScreen> {
  /// What was paid here and now: the page then speaks of what comes next.
  bool _paid = false;

  /// As it was when the page opened: only then may it say that the stop is over.
  bool _wasBlocked = false;

  /// The row as it was, so that a fresh list does not take the page away.
  PayRow? _row;

  Future<void> _send(
    PayRow row,
    SellerPayments? data,
    String? reference,
  ) async {
    await ref.read(sellerPayRepositoryProvider).markPaid(row, reference);
    if (!mounted) return;
    setState(() {
      _paid = true;
      _wasBlocked =
          (data != null && blockedBy(data) != null) ||
          (row.week && row.daysLate > 0);
    });
    _fresh();
  }

  void _fresh() {
    ref
      ..invalidate(sellerPaymentsProvider)
      ..invalidate(sellerFirstProvider)
      ..invalidate(sellerCountsProvider)
      ..invalidate(payRowProvider(widget.paymentId));
  }

  @override
  Widget build(BuildContext context) {
    final answer = ref.watch(sellerPaymentsProvider);
    final data = answer.valueOrNull;
    final listed = <PayRow>[
      ...?data?.problems,
      ...?data?.toPay,
    ].where((row) => row.id == widget.paymentId).firstOrNull;
    // Not on the first screen: an older one, or one that was already sent.
    final alone = listed == null && !_paid && (data != null || answer.hasError)
        ? ref.watch(payRowProvider(widget.paymentId))
        : null;
    final row = _paid ? _row : _row = listed ?? alone?.valueOrNull ?? _row;
    if (row == null) {
      return SellerPage(
        title: context.mv('s.pay.title'),
        children: <Widget>[
          if (alone?.hasError ?? false)
            SlCard(children: <Widget>[SlNothing(context.mv('s.pay.notFound'))])
          else
            const MvWait(height: 300),
        ],
      );
    }
    final name = row.firstName;
    final words = payWords(row, paySay(context));
    final toPay = row.state == 'DUE' && !_paid;
    return SellerPage(
      key: ValueKey<String>('pay-screen-${words.state.name}'),
      title: toPay
          ? context.mv('s.pay.panel', <String, Object?>{
              'name': name,
              'sum': context.taka(row.amountPaisa),
            })
          : _paid
          ? context.mv('s.pay.done', <String, Object?>{'name': name})
          : words.title,
      children: <Widget>[
        if (_paid)
          _PaidNow(row: row, data: data, wasBlocked: _wasBlocked)
        else if (toPay)
          _ToPay(row: row, words: words, onSend: (ref) => _send(row, data, ref))
        else
          _After(row: row, words: words, onChanged: _fresh),
        if (row.week && !_paid) _Orders(row: row, toPay: toPay),
        if (!row.week && row.hireId != null)
          SlLink(
            context.mv('s.pay.seeJob'),
            onPressed: opensSeller(
              context,
              () => HireScreen(hireId: row.hireId!),
            ),
          ),
      ],
    );
  }
}

/// "1. Send the money", "2. Tell us you sent it".
class _ToPay extends ConsumerWidget {
  const _ToPay({required this.row, required this.words, required this.onSend});

  final PayRow row;
  final PayWords words;
  final Future<void> Function(String? reference) onSend;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final look = (id: row.id, hireId: row.hireId, toPay: true);
    final detail = ref.watch(payDetailProvider(look));
    final said = detail.valueOrNull;
    final payTo = said?['pay_to'] is Json ? said!['pay_to'] as Json : null;
    final may =
        ref.watch(authControllerProvider).profile?.can('market.money') ?? false;
    final name = row.firstName;
    return MvColumn(
      gap: slGap,
      children: <Widget>[
        if (words.line.isNotEmpty)
          Text(
            words.line,
            style: slText.copyWith(
              fontSize: 14,
              color: row.daysLate > 0 || row.refused ? badInk : slSoft,
            ),
          ),
        if (said == null)
          detail.hasError
              ? MvError(
                  detail.error!,
                  onRetry: () => ref.invalidate(payDetailProvider(look)),
                )
              : const MvWait(height: 280)
        else if (payTo == null) ...<Widget>[
          if (row.handle case final String handle)
            SlButton.main(
              context.mv('s.pay.message', <String, Object?>{'name': name}),
              big: true,
              onPressed: () => openChatWith(context, handle),
            ),
        ] else
          PayTo(to: payTo, name: name, paisa: row.amountPaisa),
        if (said != null && may)
          PayForm(
            name: name,
            usual: payTo == null ? null : _kindOf(payTo),
            proofOf: row.week ? row.id : null,
            title: context.mv('s.pay.step2'),
            label: context.mv('s.pay.sent', <String, Object?>{
              'sum': context.taka(row.amountPaisa),
            }),
            onSend: onSend,
          ),
      ],
    );
  }
}

String _kindOf(Json payTo) {
  final kind = payTo['kind'];
  return kind == 'BANK' || kind == 'NAGAD' ? kind as String : 'BKASH';
}

/// Where the money goes: the full number and the sum, each with its copy button.
class PayTo extends StatelessWidget {
  const PayTo({
    required this.to,
    required this.name,
    required this.paisa,
    super.key,
  });

  final Json to;
  final String name;
  final int paisa;

  @override
  Widget build(BuildContext context) {
    final kind = _kindOf(to);
    final bank = kind == 'BANK';
    final number = '${(bank ? to['account_number'] : to['number']) ?? ''}';
    return SlCard(
      key: const ValueKey<String>('pay-to'),
      title: context.mv('s.pay.step1'),
      children: <Widget>[
        const Divider(height: 1, color: slLine),
        SlRows(
          children: <Widget>[
            _Copied(
              label: context.mv('s.pay.number.$kind', <String, Object?>{
                'name': name,
              }),
              shown: context.digits(bank ? number : phoneText(number)),
              value: number,
            ),
            if (bank)
              for (final (key, field) in const <(String, String)>[
                ('s.pay.bank', 'bank_name'),
                ('s.pay.account', 'account_name'),
                ('s.pay.branch', 'branch'),
              ])
                if ('${to[field] ?? ''}'.isNotEmpty)
                  Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: <Widget>[
                      Text(context.mv(key), style: slHint),
                      Text('${to[field]}', style: slStrong),
                    ],
                  ),
            _Copied(
              label: context.mv('s.pay.amount'),
              shown: context.taka(paisa),
              // Plain digits, so a payment app takes them.
              value: paisa % 100 == 0
                  ? '${paisa ~/ 100}'
                  : (paisa / 100).toStringAsFixed(2),
            ),
          ],
        ),
        Text(context.mv('s.pay.use.$kind'), style: slHint),
      ],
    );
  }
}

/// A value and its copy button, which says for a moment that it did.
class _Copied extends StatefulWidget {
  const _Copied({
    required this.label,
    required this.shown,
    required this.value,
  });

  final String label;
  final String shown;
  final String value;

  @override
  State<_Copied> createState() => _CopiedState();
}

class _CopiedState extends State<_Copied> {
  bool _done = false;
  Timer? _timer;

  @override
  void dispose() {
    _timer?.cancel();
    super.dispose();
  }

  Future<void> _copy() async {
    await Clipboard.setData(ClipboardData(text: widget.value));
    if (!mounted) return;
    setState(() => _done = true);
    _timer?.cancel();
    _timer = Timer(const Duration(milliseconds: 2500), () {
      if (mounted) setState(() => _done = false);
    });
  }

  @override
  Widget build(BuildContext context) => Row(
    children: <Widget>[
      Expanded(
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            Text(widget.label, style: slHint),
            Text(widget.shown, style: slTitle.copyWith(fontSize: 17)),
          ],
        ),
      ),
      const SizedBox(width: 10),
      Semantics(
        liveRegion: true,
        label:
            '${context.mv(_done ? 's.pay.copied' : 's.pay.copy')}: ${widget.label}',
        excludeSemantics: true,
        button: true,
        onTap: () => unawaited(_copy()),
        child: SlButton(
          context.mv(_done ? 's.pay.copied' : 's.pay.copy'),
          onPressed: () => unawaited(_copy()),
        ),
      ),
    ],
  );
}

/// The TrxID in the form its method has, or a screenshot instead.
class PayForm extends ConsumerStatefulWidget {
  const PayForm({
    required this.name,
    required this.usual,
    required this.label,
    required this.onSend,
    this.proofOf,
    this.title,
    this.note,
    super.key,
  });

  final String name;

  /// The creator's own method: most payments go there.
  final String? usual;

  /// The week's payment a screenshot belongs to; without it only the TrxID is asked.
  final String? proofOf;
  final String label;
  final String? title;
  final String? note;
  final Future<void> Function(String? reference) onSend;

  @override
  ConsumerState<PayForm> createState() => _PayFormState();
}

class _PayFormState extends ConsumerState<PayForm> {
  final _trx = TextEditingController();
  late String _method = widget.usual ?? 'CASH';
  late bool _other = widget.usual == null;
  Uint8List? _shot;
  bool _sending = false;
  String? _error;

  @override
  void dispose() {
    _trx.dispose();
    super.dispose();
  }

  Future<void> _pick() async {
    final bytes = await pickShot(ref);
    if (!mounted) return;
    setState(() {
      _shot = bytes ?? _shot;
      _error = null;
    });
  }

  Future<void> _send() async {
    setState(() {
      _sending = true;
      _error = null;
    });
    final bad = context.mv('s.pay.shotBad');
    try {
      final shot = _shot;
      if (shot != null && widget.proofOf != null) {
        try {
          await ref
              .read(sellerPayRepositoryProvider)
              .proof(widget.proofOf!, shot, 'payment.jpg');
        } on Object {
          if (mounted) setState(() => _error = bad);
          return;
        }
      }
      await widget.onSend(
        referenceOf(_method, trxOk(_method, _trx.text) ? _trx.text : ''),
      );
    } on Object catch (error) {
      if (mounted) setState(() => _error = errorText(error));
    } finally {
      if (mounted) setState(() => _sending = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final note = trxNote(_method, _trx.text);
    // A screenshot stands in for the TrxID, but a wrong one is never sent beside it.
    final ready =
        _method == 'CASH' ||
        note == 'ok' ||
        (_shot != null && _trx.text.isEmpty);
    final who = <String, Object?>{'name': widget.name};
    return MvColumn(
      key: const ValueKey<String>('pay-form'),
      gap: slGap,
      children: <Widget>[
        SlCard(
          title: widget.title,
          children: <Widget>[
            if (_other)
              Semantics(
                label: context.mv('s.pay.how'),
                child: DropdownButtonFormField<String>(
                  key: const ValueKey<String>('pay-method'),
                  initialValue: _method,
                  isExpanded: true,
                  decoration: slInput(),
                  items: <DropdownMenuItem<String>>[
                    for (final code in payMethods.keys)
                      DropdownMenuItem<String>(
                        value: code,
                        child: Text(context.mv('s.pay.method.$code')),
                      ),
                  ],
                  onChanged: (value) => setState(() {
                    _method = value ?? _method;
                    _trx.text = trxText(_method, _trx.text);
                  }),
                ),
              ),
            if (_method == 'CASH')
              Text(context.mv('s.pay.cash', who), style: slHint)
            else
              SlField(
                key: const ValueKey<String>('pay-trx'),
                name: context.mv('s.pay.trx.$_method'),
                controller: _trx,
                example: context.mv('s.pay.trxLike'),
                capital: true,
                hint: context.mv('s.pay.note.$note', who),
                hintColor: switch (note) {
                  'ok' => const Color(0xFF0A6B4B),
                  'hint' => slSoft,
                  _ => waitInk,
                },
                onChanged: (raw) {
                  final text = trxText(_method, raw);
                  if (text != raw) {
                    _trx.value = TextEditingValue(
                      text: text,
                      selection: TextSelection.collapsed(offset: text.length),
                    );
                  }
                  setState(() {});
                },
              ),
            Wrap(
              spacing: 18,
              children: <Widget>[
                if (widget.proofOf != null)
                  SlLink(
                    context.mv(
                      _shot == null ? 's.pay.shot' : 's.pay.shotOther',
                    ),
                    key: const ValueKey<String>('pay-shot'),
                    onPressed: () => unawaited(_pick()),
                  ),
                if (!_other)
                  SlLink(
                    context.mv('s.pay.otherWay'),
                    onPressed: () => setState(() => _other = true),
                  ),
              ],
            ),
            if (_shot != null)
              Text(context.mv('s.pay.shotOn', who), style: slHint),
            if (widget.note != null) Text(widget.note!, style: slHint),
          ],
        ),
        if (_error != null) SlNote(_error!, tone: SlNoteTone.bad),
        SlButton.main(
          _sending ? context.mv('s.pay.sending') : widget.label,
          key: const ValueKey<String>('pay-send'),
          big: true,
          busy: _sending,
          onPressed: ready ? () => unawaited(_send()) : null,
        ),
      ],
    );
  }
}

/// A picture from the phone, redrawn: no place or camera data goes along.
Future<Uint8List?> pickShot(WidgetRef ref, {bool wide = false}) async {
  final make = wide
      ? (Uint8List photo) => redrawPhoto(photo, maxWidth: 1600)
      : ref.read(photoMakerProvider);
  final bytes = await ref.read(photoPickerProvider)();
  return bytes == null ? null : make(bytes);
}

/// "Samira will check it", and the next one to pay.
class _PaidNow extends StatelessWidget {
  const _PaidNow({
    required this.row,
    required this.data,
    required this.wasBlocked,
  });

  final PayRow row;
  final SellerPayments? data;
  final bool wasBlocked;

  @override
  Widget build(BuildContext context) {
    final still = data == null ? null : blockedBy(data!, without: row.id);
    final next = data == null ? null : nextToPay(data!.toPay, row.id);
    return MvColumn(
      key: const ValueKey<String>('pay-done'),
      gap: slGap,
      children: <Widget>[
        SlCard(
          children: <Widget>[
            const Align(
              alignment: AlignmentDirectional.centerStart,
              child: CircleAvatar(
                radius: 24,
                backgroundColor: Color(0xFFE3F5EC),
                child: Icon(Icons.check_rounded, color: Color(0xFF0A6B4B)),
              ),
            ),
            Semantics(
              liveRegion: true,
              child: Text(
                <String>[
                  context.mv(
                    row.week ? 's.pay.doneWeek' : 's.pay.doneJob',
                    <String, Object?>{
                      'name': row.firstName,
                      'sum': context.taka(row.amountPaisa),
                    },
                  ),
                  if (wasBlocked && data != null)
                    still == null
                        ? context.mv('s.pay.free')
                        : blockWords(still, paySay(context)),
                ].join(' '),
                style: slText,
              ),
            ),
          ],
        ),
        if (next != null)
          SlButton.main(
            context.mv('s.pay.next', <String, Object?>{
              'name': next.firstName,
              'sum': context.taka(next.amountPaisa),
            }),
            key: const ValueKey<String>('pay-next'),
            big: true,
            onPressed: () => unawaited(
              Navigator.of(context).pushReplacement<void, void>(
                MaterialPageRoute<void>(
                  builder: (_) => PayScreen(paymentId: next.id),
                ),
              ),
            ),
          ),
        SlButton(
          context.mv('s.pay.back'),
          big: true,
          onPressed: () => Navigator.of(context).pop(),
        ),
      ],
    );
  }
}

/// Sent, received or refused: what it waits for and what can still be done.
class _After extends ConsumerStatefulWidget {
  const _After({
    required this.row,
    required this.words,
    required this.onChanged,
  });

  final PayRow row;
  final PayWords words;
  final VoidCallback onChanged;

  @override
  ConsumerState<_After> createState() => _AfterState();
}

class _AfterState extends ConsumerState<_After> {
  bool _changing = false;
  bool _busy = false;
  String? _said;
  String? _error;

  Future<void> _shot() async {
    final done = context.mv('s.pay.shotOn', <String, Object?>{
      'name': widget.row.firstName,
    });
    final bad = context.mv('s.pay.shotBad');
    final bytes = await pickShot(ref);
    if (bytes == null || !mounted) return;
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await ref
          .read(sellerPayRepositoryProvider)
          .proof(widget.row.id, bytes, 'payment.jpg');
      if (mounted) setState(() => _said = done);
      widget.onChanged();
    } on Object {
      if (mounted) setState(() => _error = bad);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _change(String? reference) async {
    final done = context.mv('s.pay.changed', <String, Object?>{
      'name': widget.row.firstName,
    });
    await ref
        .read(sellerPayRepositoryProvider)
        .markPaid(widget.row, reference, change: true);
    if (!mounted) return;
    setState(() {
      _changing = false;
      _said = done;
    });
    widget.onChanged();
  }

  @override
  Widget build(BuildContext context) {
    final row = widget.row;
    final who = <String, Object?>{'name': row.firstName};
    final got = row.state == 'GOT';
    final may =
        ref.watch(authControllerProvider).profile?.can('market.money') ?? false;
    final shop =
        ref.watch(authControllerProvider).profile?.activeTenant?.name ?? '';
    return MvColumn(
      gap: slGap,
      children: <Widget>[
        SlCard(
          title: got ? context.mv('s.pay.r.title') : null,
          children: <Widget>[
            Row(
              children: <Widget>[
                Expanded(
                  child: Text(
                    context.taka(row.amountPaisa),
                    style: slTitle.copyWith(fontSize: 25),
                  ),
                ),
                const SizedBox(width: 8),
                Flexible(
                  child: SlPill(
                    context.mv(switch (row.state) {
                      'GOT' =>
                        row.autoConfirmed ? 's.pay.p.auto' : 's.pay.p.got',
                      'SENT' => 's.pay.p.sent',
                      _ => 's.pay.p.refused',
                    }, who),
                    tone: got
                        ? SlPillTone.good
                        : row.state == 'SENT'
                        ? SlPillTone.wait
                        : SlPillTone.bad,
                  ),
                ),
              ],
            ),
            if (widget.words.line.isNotEmpty)
              Text(
                widget.words.line,
                style: slText.copyWith(
                  color: row.answerBy != null ? badInk : slInk,
                ),
              ),
            const Divider(height: 1, color: slLine),
            for (final (key, value) in <(String, String)>[
              if (got) ('from', shop),
              ('to', row.name),
              ('for', payWhat(context, row)),
              ('sent', row.sentAt == null ? '' : context.moment(row.sentAt!)),
              (
                'got',
                row.confirmedAt == null ? '' : context.moment(row.confirmedAt!),
              ),
              ('how', row.trxRef == null ? '' : paidLine(row.trxRef!)),
            ])
              if (value.isNotEmpty) SlSum(context.mv('s.pay.r.$key'), value),
            if (got) Text(context.mv('s.pay.r.note'), style: slHint),
          ],
        ),
        if (_said != null) SlNote(_said!, tone: SlNoteTone.good),
        if (_error != null) SlNote(_error!, tone: SlNoteTone.bad),
        if (row.state == 'REFUSED')
          if (row.disputeId case final String id)
            _Answer(
              id: id,
              name: row.firstName,
              may: may,
              onSent: widget.onChanged,
            ),
        if (row.week && may && !got)
          if (_changing)
            PayForm(
              name: row.firstName,
              usual: row.payKind ?? 'BKASH',
              label: context.mv('s.pay.changeGo'),
              note: context.mv('s.pay.changeHint', who),
              onSend: _change,
            )
          else ...<Widget>[
            SlButton(
              context.mv('s.pay.shotSend'),
              big: true,
              busy: _busy,
              onPressed: () => unawaited(_shot()),
            ),
            if (row.state == 'SENT')
              SlButton(
                context.mv('s.pay.change'),
                key: const ValueKey<String>('pay-change'),
                big: true,
                onPressed: () => setState(() => _changing = true),
              ),
          ],
        if (!got)
          if (row.handle case final String handle)
            SlLink(
              context.mv('s.pay.talk', who),
              onPressed: () => openChatWith(context, handle),
            ),
      ],
    );
  }
}

/// "It did not come": what the creator wrote, and the shop's answer under it.
class _Answer extends ConsumerStatefulWidget {
  const _Answer({
    required this.id,
    required this.name,
    required this.may,
    required this.onSent,
  });

  final String id;
  final String name;
  final bool may;
  final VoidCallback onSent;

  @override
  ConsumerState<_Answer> createState() => _AnswerState();
}

class _AnswerState extends ConsumerState<_Answer> {
  final TextEditingController _words = TextEditingController();
  bool _busy = false;
  String? _sent;
  String? _error;

  @override
  void dispose() {
    _words.dispose();
    super.dispose();
  }

  Future<void> _send() async {
    final done = context.mv('s.pay.a.sent', <String, Object?>{
      'name': widget.name,
    });
    setState(() {
      _busy = true;
      _sent = _error = null;
    });
    try {
      await ref
          .read(sellerPayRepositoryProvider)
          .answer(widget.id, _words.text.trim());
      if (!mounted) return;
      _words.clear();
      setState(() => _sent = done);
      ref.invalidate(payWordsProvider(widget.id));
      widget.onSent();
    } on Object catch (error) {
      if (mounted) setState(() => _error = errorText(error));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final said =
        ref.watch(payWordsProvider(widget.id)).valueOrNull ?? const <PayWord>[];
    return SlCard(
      children: <Widget>[
        for (final word in said)
          MvColumn(
            gap: 2,
            children: <Widget>[
              Text(
                word.mine
                    ? context.mv('s.pay.a.you')
                    : word.side == 'CREATOR'
                    ? widget.name
                    : 'ecomsbd',
                style: slStrong,
              ),
              Text(word.body, style: slText),
            ],
          ),
        if (widget.may) ...<Widget>[
          SlField(
            key: const ValueKey<String>('pay-answer'),
            controller: _words,
            name: context.mv('s.pay.a.field'),
            example: context.mv('s.pay.a.example'),
            lines: 3,
            maxLength: 2000,
            onChanged: (_) => setState(() {}),
          ),
          SlButton.main(
            context.mv('s.pay.a.send'),
            key: const ValueKey<String>('pay-answer-send'),
            big: true,
            busy: _busy,
            onPressed: _words.text.trim().length < 3
                ? null
                : () => unawaited(_send()),
          ),
        ],
        if (_sent != null) SlNote(_sent!, tone: SlNoteTone.good),
        if (_error != null) SlNote(_error!, tone: SlNoteTone.bad),
      ],
    );
  }
}

/// The orders behind a week's payment, and what was taken off for one that came back.
class _Orders extends ConsumerWidget {
  const _Orders({required this.row, required this.toPay});

  final PayRow row;
  final bool toPay;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final detail = ref
        .watch(payDetailProvider((id: row.id, hireId: null, toPay: toPay)))
        .valueOrNull;
    if (detail == null) return const SizedBox.shrink();
    int paisa(Json json, String key) => (json[key] as num?)?.toInt() ?? 0;
    String title(Json json) =>
        ((context.bangla ? json['title_bn'] : null) ??
                json['title_en'] ??
                json['order_number'] ??
                '')
            as String;
    final orders = jsonRows(detail['commissions']);
    final off = jsonRows(detail['taken_off']);
    if (orders.isEmpty && off.isEmpty) return const SizedBox.shrink();
    final say = paySay(context);
    return SlCard(
      children: <Widget>[
        Theme(
          data: Theme.of(context).copyWith(dividerColor: Colors.transparent),
          child: ExpansionTile(
            tilePadding: EdgeInsets.zero,
            childrenPadding: EdgeInsets.zero,
            initiallyExpanded: row.takenOffPaisa > 0,
            title: Text(
              context.mv('s.pay.seeOrders', <String, Object?>{'n': row.orders}),
              style: slStrong,
            ),
            children: <Widget>[
              MvColumn(
                gap: 8,
                children: <Widget>[
                  if (row.takenOffPaisa > 0)
                    Text(takenOff(row, say), style: slHint),
                  for (final one in orders)
                    SlSum(
                      context.digits(title(one)),
                      context.taka(paisa(one, 'net_to_creator_paisa')),
                    ),
                  for (final one in off)
                    SlSum(
                      '${context.digits(title(one))}. ${context.mv(one['returned'] == true ? 's.pay.o.returned' : 's.pay.o.fixed')}',
                      '−${context.taka(paisa(one, 'amount_paisa'))}',
                    ),
                ],
              ),
            ],
          ),
        ),
      ],
    );
  }
}

/// The ecomsbd bill of a month, paid with a bKash or Nagad TrxID.
class BillPayScreen extends ConsumerStatefulWidget {
  const BillPayScreen({required this.bill, super.key});

  final FeeInvoice bill;

  @override
  ConsumerState<BillPayScreen> createState() => _BillPayScreenState();
}

class _BillPayScreenState extends ConsumerState<BillPayScreen> {
  final _payer = TextEditingController();
  final _trx = TextEditingController();
  String _method = 'BKASH';
  bool _busy = false;
  Object? _error;

  @override
  void dispose() {
    _payer.dispose();
    _trx.dispose();
    super.dispose();
  }

  Future<void> _pay() async {
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await ref
          .read(moneyRepositoryProvider)
          .payFee(
            widget.bill.id,
            method: _method,
            payerNumber: plainDigits(_payer.text.trim()),
            trxId: _trx.text.trim(),
          );
      ref
        ..invalidate(feeInvoicesProvider)
        ..invalidate(sellerPaymentsProvider)
        ..invalidate(sellerFirstProvider);
      if (mounted) Navigator.of(context).pop();
    } on Object catch (error) {
      if (mounted) setState(() => _error = error);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) => SellerPage(
    title: context.mv('s.bill.of', <String, Object?>{
      'month': context.month(widget.bill.month),
    }),
    children: <Widget>[
      SlNavy(
        children: <Widget>[
          Text(context.mv('s.pay.amount'), style: SlNavy.soft),
          Text(context.taka(widget.bill.amountPaisa), style: SlNavy.sum),
        ],
      ),
      SlCard(
        title: context.mv('s.bill.trx'),
        children: <Widget>[
          SlSegments(
            at: _method,
            onTap: (method) => setState(() => _method = method),
            items: <(String, String)>[
              for (final code in const <String>['BKASH', 'NAGAD'])
                (code, context.mv('s.pay.method.$code')),
            ],
          ),
          SlField(
            name: context.tr('money.fee.payer'),
            controller: _payer,
            keyboard: TextInputType.phone,
            maxLength: 20,
            onChanged: (_) => setState(() {}),
          ),
          SlField(
            name: context.tr('money.fee.trx'),
            controller: _trx,
            capital: true,
            maxLength: 40,
            onChanged: (_) => setState(() {}),
          ),
        ],
      ),
      if (_error != null) MvError(_error!),
      SlButton.main(
        context.tr('money.fee.send'),
        big: true,
        busy: _busy,
        onPressed: _payer.text.trim().isEmpty || _trx.text.trim().isEmpty
            ? null
            : () => unawaited(_pay()),
      ),
    ],
  );
}
