import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:url_launcher/url_launcher.dart';

import '../../data/hire/deliver.dart' show fileFormats;
import '../../data/hire/work.dart';
import '../../data/market/market_v2.dart' show jsonRows;
import '../../data/market/market_v2_api.dart' show sellerCountsProvider;
import '../../data/seller/home.dart' show sellerFirstProvider;
import '../../data/seller/jobs.dart';
import '../../data/seller/payments.dart' show plainDigits;
import '../hire/hire_page.dart' show errorText;
import '../hire/hire_screens.dart' show HireScreen;
import '../market_deals/deal_video.dart' show VideoPoster;
import '../market_v2/mv_ui.dart';
import 'seller_ui.dart';

final _hireProvider = FutureProvider.autoDispose.family<HireRow, String>(
  (ref, id) => ref.watch(hireWorkRepositoryProvider).hire(id),
);

/// The draft of a job (`PhoneReview`, D13): the video, the day to answer by, what was asked
/// for as a list to tick, notes at a time in the video, and two buttons.
class ReviewScreen extends ConsumerStatefulWidget {
  const ReviewScreen({required this.hireId, super.key});

  final String hireId;

  @override
  ConsumerState<ReviewScreen> createState() => _ReviewScreenState();
}

class _ReviewScreenState extends ConsumerState<ReviewScreen> {
  final _note = TextEditingController();
  final _time = TextEditingController();
  final _words = TextEditingController();
  List<String> _checked = const <String>[];
  String? _checkedOf;
  bool _asking = false;
  bool _busy = false;
  String? _wrong;
  Object? _error;

  /// approved, asked or refused: what was answered here and now.
  String? _answered;
  HireRow? _hire;

  @override
  void dispose() {
    _note.dispose();
    _time.dispose();
    _words.dispose();
    super.dispose();
  }

  /// What was ticked stays on this phone; it is only the shop's own memory.
  Future<void> _readChecks(String key) async {
    _checkedOf = key;
    try {
      final saved = (await SharedPreferences.getInstance()).getStringList(key);
      if (mounted && saved != null) setState(() => _checked = saved);
    } on Object {
      // Without a memory nothing is ticked.
    }
  }

  Future<void> _tick(String line) async {
    final key = _checkedOf!;
    final next = <String>[
      for (final one in _checked)
        if (one != line) one,
      if (!_checked.contains(line)) line,
    ];
    setState(() => _checked = next);
    try {
      await (await SharedPreferences.getInstance()).setStringList(key, next);
    } on Object {
      // The tick is lost when the page closes.
    }
  }

  Future<bool> _run(Future<void> Function() work) async {
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await work();
      return true;
    } on Object catch (error) {
      if (mounted) setState(() => _error = error);
      return false;
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<HireRow> _step(String path, Json body) => ref
      .read(hireWorkRepositoryProvider)
      .hireStep(widget.hireId, 'drafts/$path', body);

  Future<void> _addNote(String draft) async {
    final typed = plainDigits(_time.text.trim());
    final seconds = typed.isEmpty ? null : secondsOf(typed);
    if (typed.isNotEmpty && seconds == null) {
      setState(() => _wrong = 'time');
      return;
    }
    setState(() => _wrong = null);
    final saved = await _run(
      () => _step('$draft/notes', <String, dynamic>{
        'body': _note.text.trim(),
        'at_seconds': ?seconds,
      }),
    );
    if (!saved || !mounted) return;
    _note.clear();
    _time.clear();
    ref.invalidate(_hireProvider(widget.hireId));
  }

  Future<void> _answer(String how, String draft, List<DraftNote> notes) async {
    final text = changeText(notes, _words.text);
    if (how == 'asked' && text.length < 5) {
      setState(() => _wrong = 'words');
      return;
    }
    setState(() => _wrong = null);
    final reason = _words.text.trim();
    final done = await _run(
      () => switch (how) {
        'approved' => _step('$draft/approve', const <String, dynamic>{}),
        'asked' => _step('$draft/request-revision', <String, dynamic>{
          'note': text,
        }),
        _ => _step('$draft/reject', <String, dynamic>{
          'reason': reason.isEmpty ? null : reason,
        }),
      },
    );
    if (!done || !mounted) return;
    setState(() => _answered = how);
    ref
      ..invalidate(hireListProvider)
      ..invalidate(sellerFirstProvider)
      ..invalidate(sellerCountsProvider);
  }

  @override
  Widget build(BuildContext context) {
    final answer = ref.watch(_hireProvider(widget.hireId));
    final hire = _answered == null
        ? _hire = answer.valueOrNull ?? _hire
        : _hire;
    if (hire == null) {
      return SellerPage(
        title: context.mv('s.job.do.watch'),
        children: <Widget>[
          if (answer.hasError)
            MvError(
              answer.error!,
              onRetry: () => ref.invalidate(_hireProvider(widget.hireId)),
            )
          else
            const MvWait(height: 420),
        ],
      );
    }
    if (_answered != null) return _done(context, hire);
    final work = hire.deliverable;
    if (work == null || work['state'] != 'IN_REVIEW') {
      // Answered already, here or on another device: the job's own page says where it is.
      return HireScreen(hireId: widget.hireId);
    }
    return _review(context, hire, work);
  }

  Widget _review(BuildContext context, HireRow hire, Json work) {
    final draft = '${work['id']}';
    final round = ((work['revision_count'] as num?)?.toInt() ?? 0) + 1;
    final key = 'ecomsbd.job-check.${hire.id}.$round';
    if (_checkedOf != key) unawaited(_readChecks(key));
    final who = <String, Object?>{'name': hire.firstName};
    final lines = askedFor(
      hire.json['brief'],
      not: (what) => context.mv('s.rev.not', <String, Object?>{'what': what}),
      paid: fileFormats.contains(hire.format) ? null : context.mv('s.rev.paid'),
    );
    final notes = notesOf(<DraftNote>[
      for (final row in jsonRows(work['notes'])) DraftNote.fromJson(row),
    ], round);
    final left = (work['revisions_left'] as num?)?.toInt() ?? 0;
    final sent = DateTime.tryParse('${work['draft_submitted_at'] ?? ''}');
    final by = DateTime.tryParse('${work['review_due_at'] ?? ''}');
    final fee = (hire.json['kill_fee_paisa'] as num?)?.toInt() ?? 0;
    final refuse = fee > 0
        ? context.mv('s.rev.refuse', <String, Object?>{
            'pct': ((hire.json['kill_fee_bps'] as num? ?? 0) / 100).round(),
            'sum': context.taka(fee),
          })
        : context.mv('s.rev.refuseFree');
    final said = '${work['draft_note'] ?? ''}'.trim();
    final last = '${work['revision_note'] ?? ''}'.trim();
    return SellerPage(
      key: const ValueKey<String>('review-draft'),
      title: context.jobTitle(hire.title),
      foot: _asking
          ? null
          : Row(
              children: <Widget>[
                Expanded(
                  child: SlButton(
                    context.mv(left > 0 ? 's.rev.ask' : 's.rev.refuseTitle'),
                    key: const ValueKey<String>('ask-changes'),
                    big: true,
                    onPressed: _busy
                        ? null
                        : () => setState(() => _asking = true),
                  ),
                ),
                const SizedBox(width: 9),
                Expanded(
                  child: SlButton.main(
                    context.mv('s.rev.approveShort'),
                    key: const ValueKey<String>('approve-draft'),
                    big: true,
                    busy: _busy,
                    onPressed: () =>
                        unawaited(_answer('approved', draft, notes)),
                  ),
                ),
              ],
            ),
      children: <Widget>[
        _Film(work: work, title: context.jobTitle(hire.title)),
        Text(
          context.mv(sent == null ? 's.rev.sentNoDay' : 's.rev.sent', {
            'name': hire.counterpart,
            'when': sent == null ? '' : context.moment(sent),
          }),
          style: slHint,
        ),
        if (by != null)
          SlNote(
            '${context.mv('s.rev.by', <String, Object?>{'when': context.weekday(by)})} ${context.mv('s.rev.after')}',
            key: const ValueKey<String>('review-deadline'),
            tone: SlNoteTone.wait,
          ),
        if (said.isNotEmpty) Text('${hire.firstName}: “$said”', style: slText),
        if (last.isNotEmpty)
          MvColumn(
            key: const ValueKey<String>('review-last'),
            gap: 2,
            children: <Widget>[
              Text(context.mv('s.rev.last'), style: slStrong),
              Text(last, style: slText),
            ],
          ),
        if (lines.isNotEmpty)
          SlCard(
            title: context.mv('s.rev.asked'),
            aside: Text(
              context.mv('s.rev.done', <String, Object?>{
                'n': lines.where(_checked.contains).length,
                'all': lines.length,
              }),
              style: slHint,
            ),
            children: <Widget>[
              for (final line in lines)
                Semantics(
                  checked: _checked.contains(line),
                  child: InkWell(
                    onTap: () => unawaited(_tick(line)),
                    child: ConstrainedBox(
                      constraints: const BoxConstraints(minHeight: 44),
                      child: Row(
                        children: <Widget>[
                          Icon(
                            _checked.contains(line)
                                ? Icons.check_box_rounded
                                : Icons.check_box_outline_blank_rounded,
                            color: _checked.contains(line)
                                ? slTeal
                                : const Color(0xFF9AA1B0),
                          ),
                          const SizedBox(width: 9),
                          Expanded(child: Text(line, style: slText)),
                        ],
                      ),
                    ),
                  ),
                ),
            ],
          ),
        SlCard(
          title: context.mv('s.rev.notes'),
          children: <Widget>[
            if (notes.isEmpty)
              Text(context.mv('s.rev.noNotes'), style: slHint)
            else
              SlRows(
                children: <Widget>[
                  for (final note in notes)
                    Text.rich(
                      TextSpan(
                        children: <InlineSpan>[
                          if (note.seconds != null)
                            TextSpan(
                              text:
                                  '${context.digits(clockText(note.seconds!))}  ',
                              style: slStrong.copyWith(color: slBrandInk),
                            ),
                          if (!note.mine) TextSpan(text: '${hire.firstName}: '),
                          TextSpan(text: note.body),
                        ],
                      ),
                      style: slText,
                    ),
                ],
              ),
            Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: <Widget>[
                SizedBox(
                  width: 82,
                  child: SlField(
                    controller: _time,
                    example: context.digits('0:32'),
                    keyboard: TextInputType.datetime,
                    maxLength: 6,
                  ),
                ),
                const SizedBox(width: 8),
                Expanded(
                  child: SlField(
                    key: const ValueKey<String>('review-note'),
                    controller: _note,
                    example: context.mv('s.rev.add'),
                    maxLength: 500,
                    onChanged: (_) => setState(() {}),
                  ),
                ),
              ],
            ),
            if (_wrong == 'time')
              Text(
                context.mv('s.rev.timeWrong'),
                style: slHint.copyWith(color: badInk),
              ),
            Align(
              alignment: AlignmentDirectional.centerStart,
              child: SlButton(
                context.mv('s.rev.addGo'),
                onPressed: _busy || _note.text.trim().isEmpty
                    ? null
                    : () => unawaited(_addNote(draft)),
              ),
            ),
          ],
        ),
        if (_error != null) SlNote(errorText(_error!), tone: SlNoteTone.bad),
        if (_asking)
          SlCard(
            title: context.mv(
              left > 0 ? 's.rev.askTitle' : 's.rev.refuseTitle',
            ),
            children: <Widget>[
              if (left > 0 && notes.any((note) => note.mine))
                Text(
                  context.mv('s.rev.along', <String, Object?>{
                    'n': notes.where((note) => note.mine).length,
                  }),
                  style: slHint,
                ),
              if (left == 0) Text(refuse, style: slText),
              SlField(
                key: const ValueKey<String>('review-words'),
                name: context.mv(left > 0 ? 's.rev.what' : 's.rev.why', who),
                controller: _words,
                lines: 3,
                maxLength: left > 0 ? 1000 : 300,
                bad: _wrong == 'words' ? context.mv('s.rev.needWords') : null,
              ),
              SlButton.main(
                context.mv(left > 0 ? 's.rev.send' : 's.rev.refuseGo', who),
                key: const ValueKey<String>('send-changes'),
                big: true,
                busy: _busy,
                onPressed: () => unawaited(
                  _answer(left > 0 ? 'asked' : 'refused', draft, notes),
                ),
              ),
              SlButton(
                context.mv('mv.cancel'),
                big: true,
                onPressed: () => setState(() => _asking = false),
              ),
            ],
          ),
        Text(
          '${left > 0 ? context.mv('s.rev.left', <String, Object?>{'n': left}) : context.mv('s.rev.noneLeft')} $refuse',
          style: slHint,
        ),
      ],
    );
  }

  Widget _done(BuildContext context, HireRow hire) {
    final who = <String, Object?>{'name': hire.firstName};
    final (title, body) = switch (_answered) {
      'approved' => ('s.rev.approved', 's.rev.approvedBody'),
      'asked' => ('s.rev.askedDone', 's.rev.askedDoneBody'),
      _ => ('s.rev.refused', 's.rev.refusedBody'),
    };
    return SellerPage(
      key: ValueKey<String>('review-$_answered'),
      title: context.mv(title, who),
      children: <Widget>[
        SlCard(
          children: <Widget>[
            Semantics(
              liveRegion: true,
              child: Text(context.mv(body, who), style: slText),
            ),
          ],
        ),
        SlButton.main(
          context.mv('s.rev.back'),
          big: true,
          onPressed: () => Navigator.of(context).pop(),
        ),
        SlButton(
          context.mv('s.job.do.open'),
          big: true,
          onPressed: () => unawaited(
            Navigator.of(context).pushReplacement<void, void>(
              MaterialPageRoute<void>(
                builder: (_) => HireScreen(hireId: hire.id),
              ),
            ),
          ),
        ),
      ],
    );
  }
}

/// The draft itself: the file plays here, a link opens in its own app; then the pictures.
class _Film extends StatelessWidget {
  const _Film({required this.work, required this.title});

  final Json work;
  final String title;

  @override
  Widget build(BuildContext context) {
    final url = work['draft_url'] as String?;
    final film = playable(url);
    final pictures = <String>[
      for (final row in jsonRows(work['draft_images']))
        if (row['url'] is String) row['url'] as String,
    ];
    void open(String to) => unawaited(
      launchUrl(Uri.parse(to), mode: LaunchMode.externalApplication),
    );
    return MvColumn(
      gap: 9,
      children: <Widget>[
        if (film.file)
          ClipRRect(
            borderRadius: const BorderRadius.all(Radius.circular(14)),
            child: ColoredBox(
              color: slNavy,
              child: VideoPoster(
                key: const ValueKey<String>('draft-film'),
                poster: null,
                title: title,
                load: () async => url,
              ),
            ),
          )
        else if (film.youtube != null)
          ClipRRect(
            borderRadius: const BorderRadius.all(Radius.circular(14)),
            child: ColoredBox(
              color: slNavy,
              child: VideoPoster(
                key: const ValueKey<String>('draft-film'),
                poster: 'https://i.ytimg.com/vi/${film.youtube}/hqdefault.jpg',
                title: title,
                onTap: () => open(url!),
              ),
            ),
          )
        else if (url != null)
          SlButton(
            context.mv('s.rev.open'),
            big: true,
            icon: Icons.play_circle_outline_rounded,
            onPressed: () => open(url),
          ),
        if (pictures.isNotEmpty)
          SizedBox(
            height: 132,
            child: ListView.separated(
              scrollDirection: Axis.horizontal,
              itemCount: pictures.length,
              separatorBuilder: (_, _) => const SizedBox(width: 8),
              itemBuilder: (context, i) => ClipRRect(
                borderRadius: const BorderRadius.all(Radius.circular(12)),
                child: GestureDetector(
                  onTap: () => open(pictures[i]),
                  child: Image.network(
                    pictures[i],
                    width: 132,
                    height: 132,
                    fit: BoxFit.cover,
                    cacheWidth: 396,
                    semanticLabel: title,
                    errorBuilder: (_, _, _) => const SizedBox(width: 132),
                  ),
                ),
              ),
            ),
          ),
      ],
    );
  }
}
