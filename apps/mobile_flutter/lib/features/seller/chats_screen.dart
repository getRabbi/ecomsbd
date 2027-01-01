import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../app/providers.dart';
import '../../data/market/deals.dart';
import '../../data/market/market_v2_api.dart' show sellerCountsProvider;
import '../../data/seller/chats.dart';
import '../../data/seller/jobs.dart';
import '../hire/hire_page.dart' show errorText;
import '../hire/hire_screens.dart' show HireScreen;
import '../market_deals/sponsored_card.dart';
import '../market_v2/mv_ui.dart';
import 'pay_screen.dart' show pickShot;
import 'review_screen.dart';
import 'seller_go.dart' show openCreator;
import 'seller_ui.dart';

/// Opens one chat.
void openChat(BuildContext context, String threadId) =>
    unawaited(openSeller<void>(context, ChatScreen(threadId: threadId)));

/// Opens the newest chat with a creator; without one, their page, where a chat starts.
void openChatWith(BuildContext context, String handle) =>
    unawaited(openSeller<void>(context, ChatsScreen(handle: handle)));

/// A time today, else the day.
String chatTime(BuildContext context, DateTime at) {
  final here = at.toLocal();
  final now = DateTime.now();
  return here.year == now.year && here.month == now.month && here.day == now.day
      ? context.digits(TimeOfDay.fromDateTime(here).format(context))
      : context.shortDate(at);
}

/// All chats of the shop, with a search.
class ChatsScreen extends ConsumerStatefulWidget {
  const ChatsScreen({this.handle, super.key});

  /// Starts with the chats of this creator.
  final String? handle;

  @override
  ConsumerState<ChatsScreen> createState() => _ChatsScreenState();
}

class _ChatsScreenState extends ConsumerState<ChatsScreen> {
  late final TextEditingController _words = TextEditingController(
    text: widget.handle ?? '',
  );
  bool _sent = false;

  @override
  void dispose() {
    _words.dispose();
    super.dispose();
  }

  Future<void> _open(String id) async {
    await openSeller<void>(context, ChatScreen(threadId: id));
    if (!mounted) return;
    ref
      ..invalidate(threadsProvider)
      ..invalidate(sellerCountsProvider);
  }

  @override
  Widget build(BuildContext context) {
    final answer = ref.watch(threadsProvider);
    final threads = answer.valueOrNull;
    final handle = widget.handle;
    if (handle != null && threads != null && !_sent) {
      _sent = true;
      final id = chatWith(threads, handle);
      if (id != null) {
        WidgetsBinding.instance.addPostFrameCallback((_) {
          if (mounted) unawaited(_open(id));
        });
      }
    }
    final shown = findChats(threads ?? const <ThreadSummary>[], _words.text);
    return SellerPage(
      key: const ValueKey<String>('chats'),
      title: context.mv('nav.messages'),
      onRefresh: () => ref.refresh(threadsProvider.future),
      children: <Widget>[
        if (threads == null && answer.hasError)
          MvError(answer.error!, onRetry: () => ref.invalidate(threadsProvider))
        else if (threads == null)
          const MvWait(height: 320)
        else if (threads.isEmpty)
          SlNothing(
            context.mv('s.msg.empty'),
            hint: context.mv('s.msg.emptyHint'),
            action: handle == null
                ? null
                : SlButton.main(
                    context.mv('s.msg.page'),
                    onPressed: () => openCreator(context, handle),
                  ),
          )
        else ...<Widget>[
          SlField(
            key: const ValueKey<String>('chats-search'),
            controller: _words,
            example: context.mv('s.msg.search'),
            onChanged: (_) => setState(() {}),
          ),
          if (shown.isEmpty)
            SlNothing(
              context.mv('s.msg.none'),
              action: handle == null
                  ? null
                  : SlButton(
                      context.mv('s.msg.page'),
                      onPressed: () => openCreator(context, handle),
                    ),
            )
          else
            SlCard(
              children: <Widget>[
                SlRows(
                  children: <Widget>[
                    for (final thread in shown)
                      _ChatRow(
                        thread,
                        onTap: () => unawaited(_open(thread.id)),
                      ),
                  ],
                ),
              ],
            ),
        ],
      ],
    );
  }
}

String _nameOf(Counterpart who) => who.name.isNotEmpty
    ? who.name
    : who.handle == null
    ? ''
    : '@${who.handle}';

class _ChatRow extends StatelessWidget {
  const _ChatRow(this.thread, {required this.onTap});

  final ThreadSummary thread;
  final VoidCallback onTap;

  String? _last(BuildContext context) {
    final body = thread.lastBody;
    if (body == null) return null;
    if (thread.lastKind == 'SYSTEM') {
      return context.maybe('deal.inbox.system.$body');
    }
    if (thread.lastKind == 'SPONSORED') return context.mv('deal.sponsor.make');
    final offer = thread.lastKind == 'OFFER' ? offerTermsOf(body) : null;
    return offer == null
        ? body
        : context.mv('deal.inbox.offerLabel', <String, Object?>{
            'rate': context.digits(rateLabel(offer)),
          });
  }

  @override
  Widget build(BuildContext context) {
    final who = thread.counterpart;
    final last = _last(context);
    final about = context.jobTitle(thread.title(bangla: context.bangla));
    final fresh = thread.unread > 0;
    return InkWell(
      key: ValueKey<String>('chat-${thread.id}'),
      onTap: onTap,
      child: Padding(
        padding: const EdgeInsets.symmetric(vertical: 10),
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            MvFace(name: _nameOf(who), url: who.photo, size: 44),
            const SizedBox(width: 10),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: <Widget>[
                  Text(_nameOf(who), style: slStrong),
                  if (about.isNotEmpty)
                    Text(
                      about,
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: slHint,
                    ),
                  if (last != null)
                    Text(
                      last,
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: fresh ? slStrong : slText,
                    ),
                ],
              ),
            ),
            const SizedBox(width: 8),
            Column(
              crossAxisAlignment: CrossAxisAlignment.end,
              children: <Widget>[
                if (thread.lastAt case final DateTime at)
                  Text(chatTime(context, at), style: slHint),
                if (fresh)
                  Semantics(
                    label: context.mv('s.msg.new', <String, Object?>{
                      'n': context.digits(thread.unread),
                    }),
                    excludeSemantics: true,
                    child: Container(
                      margin: const EdgeInsets.only(top: 4),
                      padding: const EdgeInsets.symmetric(
                        horizontal: 7,
                        vertical: 2,
                      ),
                      decoration: BoxDecoration(
                        color: slMain,
                        borderRadius: BorderRadius.circular(99),
                      ),
                      child: Text(
                        context.digits(thread.unread),
                        style: slHint.copyWith(
                          color: Colors.white,
                          fontWeight: FontWeight.w700,
                        ),
                      ),
                    ),
                  ),
              ],
            ),
          ],
        ),
      ),
    );
  }
}

/// One chat (`PhoneMessages`): the words, the video that waits, short answers and the box.
class ChatScreen extends ConsumerStatefulWidget {
  const ChatScreen({required this.threadId, super.key});

  final String threadId;

  @override
  ConsumerState<ChatScreen> createState() => _ChatScreenState();
}

class _ChatScreenState extends ConsumerState<ChatScreen> {
  final TextEditingController _body = TextEditingController();
  final TextEditingController _rate = TextEditingController();
  final FocusNode _focus = FocusNode();
  List<String>? _ideas;
  bool _thinking = false;
  bool _busy = false;
  String? _error;

  @override
  void dispose() {
    _body.dispose();
    _rate.dispose();
    _focus.dispose();
    super.dispose();
  }

  Future<bool> _run(Future<void> Function(DealsRepository deals) action) async {
    setState(() {
      _busy = true;
      _error = null;
    });
    var done = false;
    try {
      await action(ref.read(dealsRepositoryProvider));
      done = true;
      ref.invalidate(threadPageProvider(widget.threadId));
    } on Object catch (error) {
      if (mounted) setState(() => _error = errorText(error));
    }
    if (mounted) setState(() => _busy = false);
    return done;
  }

  Future<void> _send() async {
    final text = _body.text.trim();
    if (text.isEmpty || _busy) return;
    final sent = await _run((deals) => deals.send(widget.threadId, text));
    if (sent && mounted) {
      _body.clear();
      setState(() => _ideas = null);
    }
  }

  Future<void> _picture() async {
    final photo = await pickShot(ref);
    if (photo == null || !mounted) return;
    final sent = await _run(
      (deals) => deals.sendPicture(widget.threadId, photo),
    );
    if (!sent && mounted) {
      setState(() => _error = context.mv('s.msg.attachBad'));
    }
  }

  /// Ideas only fill the box; nothing is sent until Send.
  Future<void> _suggest() async {
    setState(() {
      _thinking = true;
      _error = null;
    });
    try {
      final ideas = await ref
          .read(dealsRepositoryProvider)
          .smartReplies(widget.threadId);
      if (mounted) setState(() => _ideas = ideas);
    } on Object catch (error) {
      if (mounted) setState(() => _error = errorText(error));
    } finally {
      if (mounted) setState(() => _thinking = false);
    }
  }

  void _fill(String words) {
    _body
      ..text = words
      ..selection = TextSelection.collapsed(offset: words.length);
    _focus.requestFocus();
  }

  /// Another commission, or the answer to the creator's own offer.
  Future<void> _offer(ThreadPage page, {String? counterTo}) async {
    _rate.clear();
    final terms = await askSeller<Map<String, dynamic>>(
      context,
      title: context.mv('s.msg.offer'),
      builder: (sheet) => _OfferSheet(rate: _rate, bounds: page.offerBounds),
    );
    if (terms == null) return;
    await _run(
      (deals) => counterTo == null
          ? deals.offer(widget.threadId, terms)
          : deals.answerOffer(counterTo, 'counter', terms: terms),
    );
  }

  @override
  Widget build(BuildContext context) {
    final answer = ref.watch(threadPageProvider(widget.threadId));
    final page = answer.valueOrNull;
    final work = ref.watch(chatWorkProvider(widget.threadId)).valueOrNull;
    final writes =
        ref.watch(authControllerProvider).profile?.can('market.manage') ??
        false;
    final who = page?.thread.counterpart;
    final handle = who?.handle;
    return SellerPage(
      key: const ValueKey<String>('chat'),
      title: who == null ? context.mv('nav.messages') : _nameOf(who),
      action: handle == null
          ? null
          : SlButton(
              context.mv('s.msg.page'),
              onPressed: () => openCreator(context, handle),
            ),
      foot: page == null || !writes ? null : _foot(context, page, work),
      body: page == null
          ? Padding(
              padding: const EdgeInsets.all(slPage),
              child: answer.hasError
                  ? MvError(
                      answer.error!,
                      onRetry: () =>
                          ref.invalidate(threadPageProvider(widget.threadId)),
                    )
                  : const MvWait(height: 260),
            )
          : _talk(context, page, work),
    );
  }

  Widget _talk(BuildContext context, ThreadPage page, ChatWork? work) {
    final now = DateTime.now();
    final draft = work?.draft(now);
    final rows = <Widget>[
      if (work != null) _WorkLine(work, about: page.thread),
      Text(
        page.masking
            ? page.notice[context.bangla ? 'bn' : 'en']!
            : context.mv('s.msg.safe'),
        textAlign: TextAlign.center,
        style: slHint,
      ),
      for (final message in page.messages)
        if (message.sponsorship case final Sponsorship post
            when message.kind == 'SPONSORED')
          SponsoredCard(
            view: post,
            busy: _busy,
            onAction: (action, body) => unawaited(
              _run((deals) => deals.sponsorAction(post.id, action, body: body)),
            ),
          )
        else
          _Words(
            message,
            busy: _busy,
            onAnswer: (action) => unawaited(
              _run((deals) => deals.answerOffer(message.id, action)),
            ),
            onCounter: () => unawaited(_offer(page, counterTo: message.id)),
          ),
      if (draft != null)
        SlCard(
          key: const ValueKey<String>('chat-draft'),
          tint: true,
          onTap: () => unawaited(
            openSeller<void>(context, ReviewScreen(hireId: draft.id)),
          ),
          children: <Widget>[
            SlLine(
              lead: const SlMark(Icons.play_arrow_rounded),
              title: context.mv('s.msg.draft', <String, Object?>{
                'title': context.jobTitle(draft.title),
              }),
              sub: switch (draft.when('review_due_at')) {
                final DateTime at => context.mv(
                  's.msg.draftBy',
                  <String, Object?>{'when': context.moment(at)},
                ),
                null => null,
              },
            ),
            Text(
              context.mv('s.msg.draftGo'),
              style: slStrong.copyWith(color: slBrandInk),
            ),
          ],
        ),
    ];
    // The last words stay in view, also when the keyboard opens.
    return ListView.separated(
      reverse: true,
      keyboardDismissBehavior: ScrollViewKeyboardDismissBehavior.onDrag,
      padding: const EdgeInsets.all(slPage),
      itemCount: rows.length,
      separatorBuilder: (_, _) => const SizedBox(height: 10),
      itemBuilder: (_, index) => rows[rows.length - 1 - index],
    );
  }

  Widget _foot(BuildContext context, ThreadPage page, ChatWork? work) {
    final now = DateTime.now();
    final jobs = work?.jobs ?? const [];
    final about =
        work?.draft(now) ??
        jobs.where((job) => job.id == page.thread.hireId).firstOrNull ??
        jobs.firstOrNull;
    final quick = work == null
        ? null
        : quickFor(
            about == null ? null : jobNow(about, now),
            sells: work.products > 0,
          );
    final ideas = _ideas;
    return Column(
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        if (_error != null) ...<Widget>[
          SlNote(_error!, tone: SlNoteTone.bad),
          const SizedBox(height: 8),
        ],
        SingleChildScrollView(
          key: const ValueKey<String>('quick-answers'),
          scrollDirection: Axis.horizontal,
          child: Row(
            spacing: 8,
            children: <Widget>[
              if (ideas != null)
                for (final idea in ideas) SlChip(idea, onTap: () => _fill(idea))
              else if (quick != null)
                for (var i = 1; i <= quickAnswers; i++)
                  SlChip(
                    context.mv('s.msg.q.$quick$i'),
                    onTap: () => _fill(context.mv('s.msg.q.$quick$i')),
                  ),
              if (page.smartReplies)
                SlChip(
                  context.mv(_thinking ? 's.msg.suggesting' : 's.msg.suggest'),
                  onTap: _thinking ? null : () => unawaited(_suggest()),
                ),
              // A job is paid work at an agreed price: commissions belong to products only.
              if (page.thread.hireId == null)
                SlChip(
                  context.mv('s.msg.offer'),
                  key: const ValueKey<String>('chat-offer'),
                  onTap: _busy ? null : () => unawaited(_offer(page)),
                ),
              if (page.sponsoredOffers)
                SlChip(
                  context.mv('deal.sponsor.make'),
                  onTap: _busy
                      ? null
                      : () => unawaited(
                          showSponsoredOfferSheet(
                            context,
                            onSend: (fee, days, brief) => _run(
                              (deals) => deals.sponsoredOffer(
                                widget.threadId,
                                feePaisa: fee,
                                postDueDays: days,
                                brief: brief,
                              ),
                            ),
                          ),
                        ),
                ),
            ],
          ),
        ),
        if (ideas != null)
          Text(
            context.mv(
              ideas.isEmpty ? 's.msg.suggestNone' : 's.msg.suggestHint',
            ),
            style: slHint,
          ),
        const SizedBox(height: 8),
        Row(
          crossAxisAlignment: CrossAxisAlignment.end,
          children: <Widget>[
            IconButton(
              tooltip: context.mv('s.msg.attach'),
              constraints: const BoxConstraints(minWidth: 44, minHeight: 48),
              onPressed: _busy ? null : () => unawaited(_picture()),
              icon: const Icon(Icons.attach_file_rounded, color: slSoft),
            ),
            Expanded(
              child: TextField(
                key: const ValueKey<String>('chat-box'),
                controller: _body,
                focusNode: _focus,
                minLines: 1,
                maxLines: 4,
                maxLength: 2000,
                style: slText.copyWith(fontSize: 16),
                decoration: slInput(example: context.mv('s.msg.write')),
              ),
            ),
            const SizedBox(width: 8),
            SlButton.main(
              context.mv('s.msg.send'),
              key: const ValueKey<String>('chat-send'),
              big: true,
              wide: false,
              busy: _busy,
              onPressed: () => unawaited(_send()),
            ),
          ],
        ),
      ],
    );
  }
}

/// The percent, with the range the marketplace takes.
class _OfferSheet extends StatefulWidget {
  const _OfferSheet({required this.rate, required this.bounds});

  final TextEditingController rate;
  final ({int min, int max}) bounds;

  @override
  State<_OfferSheet> createState() => _OfferSheetState();
}

class _OfferSheetState extends State<_OfferSheet> {
  bool _asked = false;

  @override
  Widget build(BuildContext context) {
    final terms = percentOffer(widget.rate.text, bounds: widget.bounds);
    return MvColumn(
      gap: 12,
      children: <Widget>[
        SlField(
          key: const ValueKey<String>('offer-rate'),
          controller: widget.rate,
          name: context.mv('s.msg.offerRate'),
          keyboard: const TextInputType.numberWithOptions(decimal: true),
          bad: _asked && terms == null
              ? context.mv('deal.percentWrong', <String, Object?>{
                  'min': context.digits(hundredths(widget.bounds.min)),
                  'max': context.digits(hundredths(widget.bounds.max)),
                })
              : null,
          onChanged: (_) => setState(() => _asked = false),
        ),
        SlButton.main(
          context.mv('s.msg.offerGo'),
          key: const ValueKey<String>('offer-send'),
          big: true,
          onPressed: () => terms == null
              ? setState(() => _asked = true)
              : Navigator.of(context).pop(terms),
        ),
      ],
    );
  }
}

/// What the chat is about, and what waits between the two.
class _WorkLine extends StatelessWidget {
  const _WorkLine(this.work, {required this.about});

  final ChatWork work;
  final ThreadSummary about;

  @override
  Widget build(BuildContext context) {
    final now = DateTime.now();
    final payment = work.payment;
    final name = _nameOf(about.counterpart).split(' ').first;
    final rows = <Widget>[
      for (final job in work.jobs)
        SlLine(
          title: context.jobTitle(job.title),
          sub: jobNow(job, now).mine ? context.mv('s.job.yours') : null,
          onTap: () =>
              unawaited(openSeller<void>(context, HireScreen(hireId: job.id))),
        ),
      if (work.products > 0)
        SlLine(
          title: context.mv('s.msg.products', <String, Object?>{
            'n': context.digits(work.products),
          }),
          sub: context.mv('s.msg.delivered', <String, Object?>{
            'n': context.digits(work.delivered),
            'days': context.digits(work.days),
          }),
        ),
      if (payment != null)
        SlLine(
          title: payment.daysLate > 0
              ? context.mv('s.msg.latePay', <String, Object?>{
                  'sum': context.taka(payment.amountPaisa),
                  'n': context.digits(payment.daysLate),
                })
              : context.mv('s.msg.next', <String, Object?>{
                  'sum': context.taka(payment.amountPaisa),
                }),
          sub: payment.daysLate > 0 || payment.dueAt == null
              ? null
              : context.mv('s.pay.dueOn', <String, Object?>{
                  'day': context.shortDate(payment.dueAt!),
                }),
        ),
    ];
    if (rows.isEmpty) return const SizedBox.shrink();
    return SlCard(
      key: const ValueKey<String>('chat-work'),
      title: context.mv('s.msg.work', <String, Object?>{'name': name}),
      children: <Widget>[SlRows(children: rows)],
    );
  }
}

class _Words extends StatelessWidget {
  const _Words(
    this.message, {
    required this.busy,
    required this.onAnswer,
    required this.onCounter,
  });

  final DealMessage message;
  final bool busy;
  final ValueChanged<String> onAnswer;
  final VoidCallback onCounter;

  @override
  Widget build(BuildContext context) {
    final system = message.kind == 'SYSTEM' || message.from == 'SYSTEM';
    final text = switch (message.kind) {
      'SYSTEM' =>
        context.maybe('deal.inbox.system.${message.body}') ?? message.body,
      'OFFER' => context.mv('deal.inbox.offerLabel', <String, Object?>{
        'rate': context.digits(rateLabel(message.offerTerms)),
      }),
      _ => message.body,
    };
    final state = message.kind == 'OFFER' && message.offerState != 'OPEN'
        ? message.offerState
        : null;
    final under = <String>[
      if (state != null) context.mv('deal.inbox.offerState.$state'),
      if (message.at case final DateTime at) chatTime(context, at),
    ].join(', ');
    final mine = message.mine && !system;
    return Align(
      alignment: system
          ? Alignment.center
          : mine
          ? AlignmentDirectional.centerEnd
          : AlignmentDirectional.centerStart,
      child: ConstrainedBox(
        constraints: BoxConstraints(
          maxWidth: MediaQuery.sizeOf(context).width * 0.8,
        ),
        child: Column(
          crossAxisAlignment: system
              ? CrossAxisAlignment.center
              : mine
              ? CrossAxisAlignment.end
              : CrossAxisAlignment.start,
          children: <Widget>[
            if (system)
              Text(text ?? '', textAlign: TextAlign.center, style: slHint)
            else if (text != null && text.isNotEmpty)
              Container(
                padding: const EdgeInsets.symmetric(
                  horizontal: 13,
                  vertical: 10,
                ),
                decoration: BoxDecoration(
                  color: mine ? slNavy : Colors.white,
                  border: mine ? null : Border.all(color: slLine),
                  borderRadius: BorderRadius.circular(16),
                ),
                child: Text(
                  text,
                  style: slText.copyWith(
                    fontSize: 15,
                    color: mine ? Colors.white : slInk,
                  ),
                ),
              ),
            for (final url in message.pictures)
              Padding(
                padding: const EdgeInsets.only(top: 6),
                child: _Picture(url),
              ),
            if (under.isNotEmpty)
              Padding(
                padding: const EdgeInsets.only(top: 3),
                child: Text(under, style: slHint.copyWith(fontSize: 12)),
              ),
            if (message.openOffer && !message.mine)
              Padding(
                padding: const EdgeInsets.only(top: 6),
                child: Wrap(
                  spacing: 8,
                  runSpacing: 8,
                  children: <Widget>[
                    SlButton.main(
                      context.mv('deal.inbox.accept'),
                      onPressed: busy ? null : () => onAnswer('accept'),
                    ),
                    SlButton(
                      context.mv('deal.inbox.decline'),
                      onPressed: busy ? null : () => onAnswer('decline'),
                    ),
                    SlButton(
                      context.mv('deal.inbox.counter'),
                      onPressed: busy ? null : onCounter,
                    ),
                  ],
                ),
              ),
          ],
        ),
      ),
    );
  }
}

/// A sent picture; a tap shows it whole.
class _Picture extends StatelessWidget {
  const _Picture(this.url);

  final String url;

  Widget _image({required BoxFit fit, double? size}) => Image.network(
    url,
    width: size,
    height: size,
    fit: fit,
    cacheWidth: size == null ? null : 600,
    errorBuilder: (_, _, _) => const SizedBox(
      width: 60,
      height: 60,
      child: Icon(Icons.broken_image_outlined, color: slSoft),
    ),
  );

  @override
  Widget build(BuildContext context) => Semantics(
    button: true,
    image: true,
    label: context.mv('s.msg.picture'),
    child: InkWell(
      onTap: () => unawaited(
        openSeller<void>(
          context,
          SellerPage(
            title: context.mv('s.msg.picture'),
            body: InteractiveViewer(
              child: Center(child: _image(fit: BoxFit.contain)),
            ),
          ),
        ),
      ),
      child: ClipRRect(
        borderRadius: BorderRadius.circular(14),
        child: _image(fit: BoxFit.cover, size: 200),
      ),
    ),
  );
}
