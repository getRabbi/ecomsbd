import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../app/providers.dart';
import '../../core/api/api_error.dart';
import '../../data/auth/auth_models.dart';
import '../../data/market/deals.dart';
import '../../design/components/pills.dart';
import '../../design/components/seller_blocks.dart';
import '../../design/components/states.dart';
import '../../design/components/surfaces.dart';
import '../../design/tokens.dart';
import '../../l10n/app_locale.dart';
import '../../l10n/app_strings.dart';
import '../../widgets/brand/ecoms_logo_loader.dart';
import '../creator_studio/chat_head.dart';
import '../creator_studio/studio_page.dart' show StudioInk;
import 'sponsored_card.dart';

/// Deal chats for either persona (V5 §5.3.8, §5.4): one row per thread with
/// the unread count; a tap opens [ThreadScreen].
class DealInboxList extends ConsumerWidget {
  const DealInboxList({super.key});

  Future<void> _open(BuildContext context, WidgetRef ref, String id) async {
    await Navigator.of(
      context,
    ).push(MaterialPageRoute<void>(builder: (_) => ThreadScreen(threadId: id)));
    ref.invalidate(threadsProvider);
  }

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final bangla = activeAppLocale == AppLocale.bn;
    return ref
        .watch(threadsProvider)
        .when(
          data: (threads) => threads.isEmpty
              ? GlassCard(
                  child: EmptyState(
                    icon: Icons.forum_outlined,
                    title: context.tr('deal.inbox.empty'),
                    message: context.tr('mkt.studio.inbox'),
                  ),
                )
              : ListCard(
                  children: <Widget>[
                    for (final thread in threads)
                      ListCardRow(
                        icon: Icons.forum_outlined,
                        title: thread.counterpart.handle == null
                            ? thread.counterpart.name
                            : '@${thread.counterpart.handle}',
                        subtitle: thread.title(bangla: bangla),
                        trailing: thread.unread > 0
                            ? CircleAvatar(
                                radius: 11,
                                backgroundColor: EcomsbdColors.red,
                                child: Text(
                                  '${thread.unread}',
                                  style: const TextStyle(
                                    color: Colors.white,
                                    fontSize: 11,
                                  ),
                                ),
                              )
                            : null,
                        onTap: () => unawaited(_open(context, ref, thread.id)),
                      ),
                  ],
                ),
          loading: () => const Center(child: EcomsLogoLoader(size: 72)),
          error: (_, _) => GlassCard(
            child: EmptyState(
              icon: Icons.forum_outlined,
              title: context.tr('mkt.loadFailed'),
              message: context.tr('mkt.studio.inbox'),
              actionLabel: context.tr('common.retry'),
              onAction: () => ref.invalidate(threadsProvider),
            ),
          ),
        );
  }
}

/// One deal chat: the masking notice before a contract, messages, offers
/// (accept / decline / counter), sponsored posts (WP-M6.4) and the composer.
class ThreadScreen extends ConsumerStatefulWidget {
  const ThreadScreen({required this.threadId, super.key});

  final String threadId;

  @override
  ConsumerState<ThreadScreen> createState() => _ThreadScreenState();
}

class _ThreadScreenState extends ConsumerState<ThreadScreen> {
  final _body = TextEditingController();
  final _rate = TextEditingController();

  /// An offer was asked for with a percent that cannot be sent.
  bool _rateAsked = false;
  bool _busy = false;
  String? _error;
  // WP-M6.3: suggestions only fill the box; Send is the only way to send.
  List<String>? _replies;
  bool _suggesting = false;

  @override
  void dispose() {
    _body.dispose();
    _rate.dispose();
    super.dispose();
  }

  Future<void> _suggest() async {
    setState(() {
      _suggesting = true;
      _error = null;
    });
    try {
      final replies = await ref
          .read(dealsRepositoryProvider)
          .smartReplies(widget.threadId);
      if (mounted) setState(() => _replies = replies);
    } on ApiError catch (error) {
      if (mounted) setState(() => _error = error.displayMessage);
    } finally {
      if (mounted) setState(() => _suggesting = false);
    }
  }

  void _pick(String reply) {
    _body
      ..text = reply
      ..selection = TextSelection.collapsed(offset: reply.length);
  }

  Future<void> _run(Future<void> Function(DealsRepository) action) async {
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await action(ref.read(dealsRepositoryProvider));
      ref.invalidate(threadPageProvider(widget.threadId));
    } on ApiError catch (error) {
      if (mounted) setState(() => _error = error.displayMessage);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  void _send() {
    final text = _body.text.trim();
    if (text.isEmpty) return;
    unawaited(
      _run((repo) async {
        await repo.send(widget.threadId, text);
        _body.clear();
        if (mounted) setState(() => _replies = null);
      }),
    );
  }

  /// The percent field holds something that cannot be offered, or an offer was asked for
  /// with nothing in it.
  bool _rateWrong(({int min, int max}) bounds) =>
      (_rateAsked || _rate.text.trim().isNotEmpty) &&
      percentOffer(_rate.text, bounds: bounds) == null;

  void _offer({String? counterTo}) {
    final terms = percentOffer(
      _rate.text,
      bounds:
          ref
              .read(threadPageProvider(widget.threadId))
              .valueOrNull
              ?.offerBounds ??
          percentBounds,
    );
    if (terms == null) {
      // Said under the field: the build below reads what is typed there.
      setState(() => _rateAsked = true);
      return;
    }
    unawaited(
      _run((repo) async {
        if (counterTo == null) {
          await repo.offer(widget.threadId, terms);
        } else {
          await repo.answerOffer(counterTo, 'counter', terms: terms);
        }
        _rate.clear();
        _rateAsked = false;
      }),
    );
  }

  @override
  Widget build(BuildContext context) {
    final bangla = activeAppLocale == AppLocale.bn;
    // The Studio's own header and quick answers; a shop's chat stays as it is.
    final studio =
        ref.watch(authControllerProvider).profile?.activeTenant?.kind ==
        WorkspaceKind.creator;
    final page = ref.watch(threadPageProvider(widget.threadId));
    final screen = EcomsbdScaffold(
      topBar: GlassTopBar(
        leading: GlassBackPill(onPressed: () => Navigator.of(context).pop()),
        actions: const <Widget>[],
      ),
      child: page.when(
        data: (data) => ListView(
          padding: EdgeInsets.fromLTRB(
            EcomsbdSpacing.page,
            EcomsbdLayout.shellTopPadding(context),
            EcomsbdSpacing.page,
            EcomsbdSpacing.xl,
          ),
          children: <Widget>[
            if (studio)
              ChatHead(data.thread)
            else ...<Widget>[
              Text(
                data.thread.title(bangla: bangla),
                style: EcomsbdType.sectionTitle,
              ),
              Text(
                data.thread.counterpart.label,
                style: EcomsbdType.caption.copyWith(color: EcomsbdColors.muted),
              ),
            ],
            const SizedBox(height: 8),
            Text(
              data.masking
                  ? (bangla ? data.notice['bn']! : data.notice['en']!)
                  : context.tr(studio ? 'ms.safe' : 'deal.inbox.protection'),
              style: EcomsbdType.caption,
            ),
            const SizedBox(height: EcomsbdSpacing.md),
            for (final message in data.messages)
              if (message.kind == 'SPONSORED' && message.sponsorship != null)
                SponsoredCard(
                  view: message.sponsorship!,
                  busy: _busy,
                  onAction: (action, body) => unawaited(
                    _run(
                      (repo) => repo.sponsorAction(
                        message.sponsorship!.id,
                        action,
                        body: body,
                      ),
                    ),
                  ),
                )
              else
                _Bubble(
                  message: message,
                  busy: _busy,
                  onAnswer: (action) => unawaited(
                    _run((repo) => repo.answerOffer(message.id, action)),
                  ),
                  onCounter: () => _offer(counterTo: message.id),
                ),
            if (_error != null)
              Text(
                _error!,
                style: EcomsbdType.caption.copyWith(color: EcomsbdColors.red),
              ),
            if (data.smartReplies) ...<Widget>[
              const SizedBox(height: EcomsbdSpacing.md),
              Align(
                alignment: AlignmentDirectional.centerStart,
                child: OutlinedButton.icon(
                  key: const Key('smart-replies'),
                  onPressed: _suggesting ? null : () => unawaited(_suggest()),
                  icon: const Icon(Icons.auto_awesome_outlined, size: 18),
                  label: Text(
                    context.tr(
                      _suggesting
                          ? 'growth.reply.loading'
                          : 'growth.reply.suggest',
                    ),
                  ),
                ),
              ),
              if (_replies != null && _replies!.isEmpty)
                Text(
                  context.tr('growth.reply.none'),
                  style: EcomsbdType.caption,
                ),
              if (_replies?.isNotEmpty ?? false) ...<Widget>[
                const SizedBox(height: 6),
                for (final reply in _replies!)
                  Padding(
                    padding: const EdgeInsets.only(bottom: 6),
                    child: OutlinedButton(
                      onPressed: () => _pick(reply),
                      style: OutlinedButton.styleFrom(
                        alignment: AlignmentDirectional.centerStart,
                      ),
                      child: Text(reply, textAlign: TextAlign.start),
                    ),
                  ),
                Text(
                  context.tr('growth.reply.hint'),
                  style: EcomsbdType.caption.copyWith(
                    color: EcomsbdColors.muted,
                  ),
                ),
              ],
            ],
            const SizedBox(height: EcomsbdSpacing.md),
            if (studio) ...<Widget>[
              QuickAnswers(data.thread, onPick: _pick),
              const SizedBox(height: EcomsbdSpacing.md),
            ],
            TextField(
              controller: _body,
              maxLength: 2000,
              minLines: 1,
              maxLines: 4,
              decoration: InputDecoration(
                labelText: context.tr('deal.inbox.write'),
                counterText: '',
              ),
            ),
            const SizedBox(height: 6),
            SizedBox(
              width: double.infinity,
              child: FilledButton(
                onPressed: _busy ? null : _send,
                child: Text(context.tr('deal.inbox.send')),
              ),
            ),
            // A chat about a paid job has no commission to agree on.
            if (!studio || data.thread.hireId == null) ...<Widget>[
              const SizedBox(height: EcomsbdSpacing.md),
              Row(
                children: <Widget>[
                  Expanded(
                    child: TextField(
                      controller: _rate,
                      keyboardType: const TextInputType.numberWithOptions(
                        decimal: true,
                      ),
                      onChanged: (_) => setState(() => _rateAsked = false),
                      decoration: InputDecoration(
                        labelText: context.tr('deal.inbox.offer'),
                        helperText: context.tr('deal.inbox.offerHint'),
                        helperMaxLines: 3,
                        isDense: true,
                        errorMaxLines: 3,
                        errorText: _rateWrong(data.offerBounds)
                            ? context.tr('deal.percentWrong', <String, Object?>{
                                'min': hundredths(data.offerBounds.min),
                                'max': hundredths(data.offerBounds.max),
                              })
                            : null,
                      ),
                    ),
                  ),
                  const SizedBox(width: 8),
                  OutlinedButton(
                    onPressed: _busy ? null : _offer,
                    child: Text(context.tr('deal.inbox.makeOffer')),
                  ),
                ],
              ),
            ],
            if (data.sponsoredOffers) ...<Widget>[
              const SizedBox(height: 8),
              Align(
                alignment: AlignmentDirectional.centerStart,
                child: OutlinedButton.icon(
                  key: const Key('sponsored-offer'),
                  onPressed: _busy
                      ? null
                      : () => unawaited(
                          showSponsoredOfferSheet(
                            context,
                            onSend: (fee, days, brief) => _run(
                              (repo) => repo.sponsoredOffer(
                                widget.threadId,
                                feePaisa: fee,
                                postDueDays: days,
                                brief: brief,
                              ),
                            ),
                          ),
                        ),
                  icon: const Icon(Icons.campaign_outlined, size: 18),
                  label: Text(context.tr('deal.sponsor.make')),
                ),
              ),
            ],
          ],
        ),
        loading: () => const Center(child: EcomsLogoLoader(size: 72)),
        error: (_, _) => Center(
          child: EmptyState(
            icon: Icons.forum_outlined,
            title: context.tr('mkt.loadFailed'),
            message: context.tr('mkt.studio.inbox'),
            actionLabel: context.tr('common.retry'),
            onAction: () => ref.invalidate(threadPageProvider(widget.threadId)),
          ),
        ),
      ),
    );
    return studio ? StudioInk(child: screen) : screen;
  }
}

class _Bubble extends StatelessWidget {
  const _Bubble({
    required this.message,
    required this.busy,
    required this.onAnswer,
    required this.onCounter,
  });

  final DealMessage message;
  final bool busy;
  final void Function(String action) onAnswer;
  final VoidCallback onCounter;

  @override
  Widget build(BuildContext context) {
    final String text;
    if (message.kind == 'SYSTEM') {
      text = context.tr('deal.inbox.system.${message.body}');
    } else if (message.kind == 'OFFER') {
      text = context.tr('deal.inbox.offerLabel', <String, Object?>{
        'rate': rateLabel(message.offerTerms),
      });
    } else {
      text = message.body ?? '';
    }
    final extras = message.kind == 'OFFER'
        ? offerExtras(message.offerTerms, context.tr)
        : const <String>[];
    final align = message.kind == 'SYSTEM'
        ? Alignment.center
        : (message.mine ? Alignment.centerRight : Alignment.centerLeft);
    return Align(
      alignment: align,
      child: Container(
        margin: const EdgeInsets.only(bottom: 8),
        padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
        constraints: const BoxConstraints(maxWidth: 280),
        decoration: BoxDecoration(
          color: message.mine
              ? EcomsbdColors.greenSoft
              : const Color(0x0F000000),
          borderRadius: BorderRadius.circular(14),
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            Text(text, style: EcomsbdType.body),
            if (extras.isNotEmpty)
              Text(
                extras.join(' · '),
                style: EcomsbdType.caption.copyWith(color: EcomsbdColors.muted),
              ),
            if (message.kind == 'OFFER' &&
                message.offerState != null &&
                message.offerState != 'OPEN')
              Text(
                context.tr('deal.inbox.offerState.${message.offerState}'),
                style: EcomsbdType.caption.copyWith(color: EcomsbdColors.muted),
              ),
            if (message.openOffer && !message.mine)
              Wrap(
                spacing: 4,
                children: <Widget>[
                  TextButton(
                    onPressed: busy ? null : () => onAnswer('accept'),
                    child: Text(context.tr('deal.inbox.accept')),
                  ),
                  TextButton(
                    onPressed: busy ? null : () => onAnswer('decline'),
                    child: Text(context.tr('deal.inbox.decline')),
                  ),
                  TextButton(
                    onPressed: busy ? null : onCounter,
                    child: Text(context.tr('deal.inbox.counter')),
                  ),
                ],
              ),
          ],
        ),
      ),
    );
  }
}
