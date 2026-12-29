import 'dart:async';

import 'package:flutter/material.dart';
import 'package:url_launcher/url_launcher.dart';

import '../../data/hire/deliver.dart';
import '../../data/hire/work.dart';
import '../../design/components/surfaces.dart';
import '../../design/tokens.dart';
import '../../l10n/app_strings.dart';
import 'hire_page.dart';

/// V6 WP-H3.1: the hire page's draft and publish steps (spec §7): the creator
/// sends a draft link (timestamps where the format needs them), the seller
/// approves or asks for changes, the creator publishes with the disclosure tick
/// (or hands over UGC files), the live check, the seller's confirmation.
class DeliverableCard extends StatefulWidget {
  const DeliverableCard({
    required this.hire,
    required this.busy,
    required this.onStep,
    super.key,
  });

  final HireRow hire;
  final bool busy;

  /// Posts one step (`/v1/hires/{id}/{path}`) and shows the answer. Whether it
  /// was saved: a refused form keeps what was typed.
  final Future<bool> Function(String path, Json body) onStep;

  @override
  State<DeliverableCard> createState() => _DeliverableCardState();
}

class _StampRow {
  final from = TextEditingController();
  final to = TextEditingController();
  final label = TextEditingController();

  void dispose() {
    from.dispose();
    to.dispose();
    label.dispose();
  }
}

class _DeliverableCardState extends State<DeliverableCard> {
  final _url = TextEditingController();
  final _note = TextEditingController();
  final _rows = <_StampRow>[];
  bool _disclosure = false;
  String? _stampError;

  @override
  void initState() {
    super.initState();
    for (final s
        in widget.hire.deliverable?['timestamps'] as List<dynamic>? ??
            const <dynamic>[]) {
      final stamp = s as Json;
      _rows.add(
        _StampRow()
          ..from.text = clock((stamp['start_s'] as num).toInt())
          ..to.text = clock((stamp['end_s'] as num).toInt())
          ..label.text = stamp['label'] as String? ?? '',
      );
    }
  }

  @override
  void dispose() {
    _url.dispose();
    _note.dispose();
    for (final row in _rows) {
      row.dispose();
    }
    super.dispose();
  }

  List<Json>? _stamps() {
    final out = <Json>[];
    for (final row in _rows) {
      final start = parseClock(row.from.text);
      final end = parseClock(row.to.text);
      if (start == null || end == null) return null;
      final label = row.label.text.trim();
      out.add(<String, dynamic>{
        'start_s': start,
        'end_s': end,
        'label': label.isEmpty ? null : label,
      });
    }
    return out;
  }

  Future<void> _act(String action) async {
    final hire = widget.hire;
    final timed = timedFormats.contains(hire.format);
    final stamps = timed ? _stamps() : const <Json>[];
    if (stamps == null && (action == 'draft' || action == 'publish')) {
      setState(
        () => _stampError = context.tr('hire.d.reason.timestamps_order'),
      );
      return;
    }
    setState(() => _stampError = null);
    final url = _url.text.trim();
    final note = _note.text.trim();
    final body = switch (action) {
      'draft' => <String, dynamic>{
        'url': url.isEmpty ? null : url,
        'note': note.isEmpty ? null : note,
        'timestamps': stamps,
      },
      'files' => <String, dynamic>{'url': url},
      'publish' => <String, dynamic>{
        'url': url,
        'disclosure': _disclosure,
        'timestamps': timed ? stamps : null,
      },
      'revise' => <String, dynamic>{'note': note},
      'reject' => <String, dynamic>{'reason': note.isEmpty ? null : note},
      _ => const <String, dynamic>{},
    };
    final saved = await widget.onStep(
      deliverPath(action, hire.deliverable?['id'] as String?),
      body,
    );
    if (mounted && saved) {
      _url.clear();
      _note.clear();
    }
  }

  List<Widget> _metrics(BuildContext context, Json? metrics) {
    if (metrics == null) return const <Widget>[];
    final text = Theme.of(context).textTheme;
    final warn = text.bodySmall?.copyWith(
      color: Theme.of(context).colorScheme.error,
    );
    final latest = metrics['latest'] as Json?;
    final views = (latest?['views'] as num?)?.toInt();
    final missing = metrics['missing_since'] as String?;
    return <Widget>[
      if (latest != null && latest['available'] == true && views != null)
        HireLine(
          context.tr('hire.d.views', <String, Object?>{'n': views}),
          latest['level'] == 'T2'
              ? context.tr('hire.d.testViews')
              : latest['verified'] == true
              ? context.tr('hire.d.verified')
              : '',
        ),
      // What the platform did not give is a dash, never a zero.
      if (latest != null && latest['available'] == true && views != null)
        HireLine(
          context.tr('hire.d.counts', <String, Object?>{
            'likes': latest['likes'] ?? '—',
            'comments': latest['comments'] ?? '—',
            'shares': latest['shares'] ?? '—',
          }),
          latest['read_at'] is String
              ? context.tr('hire.d.readAt', <String, Object?>{
                  'date': dhakaMoment(latest['read_at'] as String),
                })
              : '',
        ),
      if (metrics['under_review'] == true)
        Text(context.tr('hire.d.underReview'), style: warn),
      if (missing != null && metrics['removed_at'] == null)
        Text(
          context.tr('hire.d.missingSince', <String, Object?>{
            'date': dhakaDay(missing),
          }),
          style: warn,
        ),
    ];
  }

  List<Widget> _settlement(BuildContext context, Json? row) {
    if (row == null) return const <Widget>[];
    int paisa(String key) => (row[key] as num?)?.toInt() ?? 0;
    final recheck = row['recheck_state'] as String?;
    final due = row['recheck_due_at'] as String?;
    return <Widget>[
      const SizedBox(height: EcomsbdSpacing.sm),
      Text(
        context.tr('hire.d.settled'),
        style: Theme.of(context).textTheme.titleSmall,
      ),
      if (row['kind'] == 'KILL_FEE')
        HireLine(context.tr('hire.d.killFee'), taka(paisa('kill_fee_paisa')))
      else
        HireLine(context.tr('hire.d.gross'), taka(paisa('gross_paisa'))),
      if (paisa('holdback_paisa') > 0)
        HireLine(context.tr('hire.d.held'), taka(paisa('holdback_paisa'))),
      // Paid directly, nothing goes through ecomsbd: the payments between the
      // two say what is paid.
      if (widget.hire.held && row['net_now_paisa'] != null)
        HireLine(context.tr('hire.d.paidNow'), taka(paisa('net_now_paisa'))),
      HireLine(context.tr('hire.d.fee'), taka(paisa('fee_paisa'))),
      if (widget.hire.held && paisa('refund_paisa') > 0)
        HireLine(context.tr('hire.d.refund'), taka(paisa('refund_paisa'))),
      if (recheck != null)
        HireLine(
          context.tr('hire.d.recheck.$recheck'),
          paisa('released_holdback_paisa') > 0
              ? taka(paisa('released_holdback_paisa'))
              : '',
        )
      else if (due != null)
        Text(
          context.tr('hire.d.recheckOn', <String, Object?>{
            'date': dhakaDay(due),
          }),
        ),
    ];
  }

  @override
  Widget build(BuildContext context) {
    final hire = widget.hire;
    final work = hire.deliverable;
    final actions = deliverActions(
      hire.state,
      seller: hire.seller,
      format: hire.format,
      work: work,
    );
    if (work == null && actions.isEmpty) return const SizedBox.shrink();
    final text = Theme.of(context).textTheme;
    final state = work?['state'] as String?;
    String? date(String key) {
      final value = work?[key] as String?;
      return value == null ? null : dhakaDay(value);
    }

    final publishing = actions.contains('publish');
    final creatorForm =
        actions.contains('draft') || publishing || actions.contains('files');
    final timed =
        timedFormats.contains(hire.format) && !actions.contains('files');
    return GlassCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          Text(context.tr('hire.d.title'), style: text.titleMedium),
          if (state != null) Text(context.tr('hire.d.dState.$state')),
          if (work?['draft_url'] != null)
            HireLine(
              context.tr('hire.d.round', <String, Object?>{
                'n': ((work!['revision_count'] as num?) ?? 0).toInt() + 1,
              }),
              work['draft_url'] as String,
            ),
          if (work?['revision_note'] != null && state == 'CHANGES_REQUESTED')
            Text(
              '${context.tr('hire.d.changesAsked')} ${work!['revision_note']}',
              style: text.bodySmall?.copyWith(
                color: Theme.of(context).colorScheme.error,
              ),
            ),
          if (state == 'IN_REVIEW' && date('review_due_at') != null)
            Text(
              context.tr('hire.d.reviewBy', <String, Object?>{
                'date': date('review_due_at'),
              }),
              style: text.bodySmall,
            ),
          if (state == 'APPROVED' && hire.publishFrom != null)
            Text(
              context.tr('hire.d.publishFrom', <String, Object?>{
                'date': dhakaDay(hire.publishFrom!),
              }),
            ),
          if (state == 'APPROVED' && date('publish_due_at') != null)
            Text(
              context.tr('hire.d.publishBy', <String, Object?>{
                'date': date('publish_due_at'),
              }),
            ),
          if (state == 'APPROVED' && date('late_cancel_from') != null)
            Text(
              context.tr('hire.d.lateFrom', <String, Object?>{
                'date': date('late_cancel_from'),
              }),
              style: text.bodySmall,
            ),
          if (work?['files_url'] != null)
            HireLine(
              context.tr('hire.d.filesLink'),
              work!['files_url'] as String,
            ),
          if (work?['published_url'] != null)
            HireLine(
              context.tr('hire.d.liveLink'),
              work!['published_url'] as String,
            ),
          if (state == 'FIX_NEEDED' && date('fix_by') != null)
            Text(
              context.tr('hire.d.fixBy', <String, Object?>{
                'date': date('fix_by'),
              }),
              style: text.bodySmall?.copyWith(
                color: Theme.of(context).colorScheme.error,
              ),
            ),
          if (state == 'PUBLISHED' && work?['live_check'] == 'API')
            Text(context.tr('hire.d.checkApi'), style: text.bodySmall),
          if (work?['seller_confirm_due_at'] != null &&
              work?['seller_confirmed_at'] == null)
            Text(
              context.tr('hire.d.checkSeller', <String, Object?>{
                'date': date('seller_confirm_due_at'),
              }),
              style: text.bodySmall,
            ),
          if (date('keep_live_until') != null)
            Text(
              context.tr('hire.d.keepLive', <String, Object?>{
                'date': date('keep_live_until'),
              }),
              style: text.bodySmall,
            ),
          ..._metrics(context, hire.metrics),
          ..._settlement(context, hire.settlement),
          if (creatorForm) ...<Widget>[
            const SizedBox(height: EcomsbdSpacing.sm),
            TextField(
              key: const ValueKey<String>('deliver-url'),
              controller: _url,
              keyboardType: TextInputType.url,
              decoration: InputDecoration(
                labelText: context.tr(
                  publishing
                      ? 'hire.d.liveLink'
                      : actions.contains('files')
                      ? 'hire.d.filesLink'
                      : 'hire.d.draftLink',
                ),
              ),
            ),
            if (actions.contains('draft'))
              Text(context.tr('hire.d.draftHint'), style: text.bodySmall),
            if (timed) ...<Widget>[
              const SizedBox(height: EcomsbdSpacing.sm),
              Text(context.tr('hire.d.stamps'), style: text.labelLarge),
              Text(context.tr('hire.d.stampsHint'), style: text.bodySmall),
              for (final (index, row) in _rows.indexed)
                Row(
                  children: <Widget>[
                    Expanded(
                      child: TextField(
                        key: ValueKey<String>('stamp-from-$index'),
                        controller: row.from,
                        decoration: InputDecoration(
                          labelText: context.tr('hire.d.from'),
                        ),
                      ),
                    ),
                    const SizedBox(width: EcomsbdSpacing.sm),
                    Expanded(
                      child: TextField(
                        key: ValueKey<String>('stamp-to-$index'),
                        controller: row.to,
                        decoration: InputDecoration(
                          labelText: context.tr('hire.d.to'),
                        ),
                      ),
                    ),
                    IconButton(
                      tooltip: context.tr('hire.d.removeStamp'),
                      icon: const Icon(Icons.close),
                      onPressed: () => setState(() {
                        _rows.removeAt(index).dispose();
                      }),
                    ),
                  ],
                ),
              if (_rows.length < 10)
                Align(
                  alignment: Alignment.centerLeft,
                  child: TextButton(
                    key: const ValueKey<String>('stamp-add'),
                    onPressed: () => setState(() => _rows.add(_StampRow())),
                    child: Text(context.tr('hire.d.addStamp')),
                  ),
                ),
              if (_stampError != null)
                Text(
                  _stampError!,
                  style: text.bodySmall?.copyWith(
                    color: Theme.of(context).colorScheme.error,
                  ),
                ),
            ],
            if (actions.contains('draft'))
              TextField(
                key: const ValueKey<String>('deliver-note'),
                controller: _note,
                maxLength: 500,
                decoration: InputDecoration(
                  labelText: context.tr('hire.d.note'),
                ),
              ),
            if (publishing)
              Row(
                children: <Widget>[
                  Checkbox(
                    key: const ValueKey<String>('deliver-disclosure'),
                    value: _disclosure,
                    onChanged: (v) => setState(() => _disclosure = v ?? false),
                  ),
                  Expanded(child: Text(context.tr('hire.d.disclosure'))),
                ],
              ),
            if (publishing) ...<Widget>[
              Text(
                [
                  context.tr(
                    'hire.d.disclosureSteps.${disclosureSteps(hire.platform)}',
                  ),
                  if (disclosureHelp.containsKey(hire.platform))
                    context.tr('hire.d.disclosureNote'),
                ].join(' '),
                key: const ValueKey<String>('deliver-disclosure-steps'),
                style: Theme.of(context).textTheme.bodySmall,
              ),
              if (disclosureHelp[hire.platform] case final String help)
                Align(
                  alignment: AlignmentDirectional.centerStart,
                  child: TextButton(
                    key: const ValueKey<String>('deliver-disclosure-help'),
                    onPressed: () => unawaited(
                      launchUrl(
                        Uri.parse(help),
                        mode: LaunchMode.externalApplication,
                      ),
                    ),
                    child: Text(context.tr('hire.d.disclosureHelp')),
                  ),
                ),
            ],
            const SizedBox(height: EcomsbdSpacing.sm),
            for (final action in actions)
              FilledButton(
                key: ValueKey<String>('deliver-$action'),
                onPressed: widget.busy || (action == 'publish' && !_disclosure)
                    ? null
                    : () => unawaited(_act(action)),
                child: Text(
                  context.tr(switch (action) {
                    'draft' => 'hire.d.sendDraft',
                    'files' => 'hire.d.sendFiles',
                    _ => 'hire.d.publishNow',
                  }),
                ),
              ),
          ],
          if (hire.seller && actions.isNotEmpty) ...<Widget>[
            if (actions.contains('reject'))
              Text(
                context.tr('hire.d.rejectHint'),
                style: Theme.of(context).textTheme.bodySmall,
              ),
            if (actions.contains('revise') || actions.contains('reject'))
              TextField(
                key: const ValueKey<String>('deliver-revise-note'),
                controller: _note,
                maxLength: 1000,
                decoration: InputDecoration(
                  labelText: context.tr('hire.d.askChanges'),
                ),
              ),
            Wrap(
              spacing: EcomsbdSpacing.sm,
              runSpacing: EcomsbdSpacing.sm,
              children: <Widget>[
                for (final action in actions)
                  OutlinedButton(
                    key: ValueKey<String>('deliver-$action'),
                    onPressed: widget.busy
                        ? null
                        : () => unawaited(_act(action)),
                    child: Text(context.tr('hire.d.action.$action')),
                  ),
              ],
            ),
          ],
        ],
      ),
    );
  }
}
