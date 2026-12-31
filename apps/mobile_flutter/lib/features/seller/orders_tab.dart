import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../app/providers.dart';
import '../../data/chat_orders/chat_orders.dart' show chatOrderSummaryProvider;
import '../../data/commerce/commerce_providers.dart';
import '../../data/market/market_v2.dart';
import '../../data/market/market_v2_api.dart' show sellerCountsProvider;
import '../../data/seller/home.dart' show sellerFirstProvider;
import '../../data/seller/orders.dart';
import '../../data/seller/payments.dart' show phoneText, plainDigits;
import '../hire/hire_page.dart' show errorText;
import '../market_deals/order_creator_line.dart';
import '../market_v2/mv_ui.dart';
import '../orders/call_queue_screen.dart' show dialerProvider;
import '../orders/courier_booking_sheet.dart';
import '../orders/order_detail_screen.dart';
import 'seller_go.dart';
import 'seller_ui.dart';

/// Orders that a creator brought (`PhoneOrders`, D20): the same steps and the same endpoints
/// as the Workstation, one button per order.
class SellerOrdersTab extends ConsumerStatefulWidget {
  const SellerOrdersTab({required this.onNavigate, super.key});

  final ValueChanged<String> onNavigate;

  @override
  ConsumerState<SellerOrdersTab> createState() => _SellerOrdersTabState();
}

class _SellerOrdersTabState extends ConsumerState<SellerOrdersTab> {
  static const List<String> _ranges = <String>['7', '30', '90', 'all'];

  final _search = TextEditingController();
  Timer? _typing;
  String _range = '30';
  String _text = '';

  /// Older orders, and the question they answer.
  OrdersAsked? _moreOf;
  List<BroughtOrder> _more = const <BroughtOrder>[];
  String? _next;
  bool _busy = false;
  Object? _error;

  @override
  void dispose() {
    _typing?.cancel();
    _search.dispose();
    super.dispose();
  }

  OrdersAsked get _asked =>
      (step: ref.read(orderStepProvider), range: _range, text: _text);

  void _fresh() {
    setState(() => _moreOf = null);
    ref
      ..invalidate(broughtOrdersProvider)
      ..invalidate(sellerFirstProvider)
      ..invalidate(sellerCountsProvider);
  }

  Future<void> _older(OrdersAsked asked, String cursor) async {
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final page = await ref
          .read(sellerOrdersRepositoryProvider)
          .list(asked, cursor: cursor);
      if (!mounted || _asked != asked) return;
      setState(() {
        _more = <BroughtOrder>[if (_moreOf == asked) ..._more, ...page.items];
        _moreOf = asked;
        _next = page.next;
      });
    } on Object catch (error) {
      if (mounted) setState(() => _error = error);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _open(Widget page) async {
    final changed = await openSeller<bool>(context, page);
    if ((changed ?? false) && mounted) _fresh();
  }

  @override
  Widget build(BuildContext context) {
    final step = ref.watch(orderStepProvider);
    final profile = ref.watch(authControllerProvider).profile;
    final may = profile?.can('order.write') ?? false;
    final asked = (step: step, range: _range, text: _text);
    final answer = ref.watch(broughtOrdersProvider(asked));
    final data = answer.valueOrNull;
    // Orders from an order page wait in the inbox until the shop has checked them.
    final drafts = may ? ref.watch(chatOrderSummaryProvider).valueOrNull : null;
    final toCheck = (drafts?.ready ?? 0) + (drafts?.needsInfo ?? 0);
    final follows = _moreOf == asked;
    final rows = <BroughtOrder>[...?data?.items, if (follows) ..._more];
    final next = follows ? _next : data?.next;
    return SellerTabBody(
      key: const ValueKey<String>('seller-orders'),
      onRefresh: () async {
        _fresh();
        await ref.read(broughtOrdersProvider(asked).future);
      },
      top: _Steps(
        at: step,
        data: data,
        onTap: (key) => ref.read(orderStepProvider.notifier).state = key,
      ),
      children: <Widget>[
        if (toCheck > 0)
          SlNote(
            context.mv('s.ord.inbox', <String, Object?>{'n': toCheck}),
            tone: SlNoteTone.wait,
            action: SlLink(
              context.mv('s.ord.inboxGo'),
              onPressed: () => widget.onNavigate('inbox'),
            ),
          ),
        Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            Expanded(
              child: SlField(
                key: const ValueKey<String>('orders-search'),
                controller: _search,
                example: context.mv('s.ord.search'),
                onChanged: (text) {
                  _typing?.cancel();
                  _typing = Timer(const Duration(milliseconds: 350), () {
                    if (mounted) setState(() => _text = text.trim());
                  });
                },
              ),
            ),
            const SizedBox(width: 8),
            MenuAnchor(
              menuChildren: <Widget>[
                for (final range in _ranges)
                  MenuItemButton(
                    leadingIcon: Icon(
                      Icons.check_rounded,
                      size: 18,
                      color: range == _range ? slMain : Colors.transparent,
                    ),
                    onPressed: () => setState(() => _range = range),
                    child: Text(context.mv('s.ord.range.$range')),
                  ),
              ],
              builder: (context, menu, _) => SlButton(
                _range == 'all'
                    ? context.mv('s.ord.all')
                    : context.mv('s.an.days', <String, Object?>{
                        'n': int.parse(_range),
                      }),
                icon: Icons.calendar_today_outlined,
                onPressed: () => menu.isOpen ? menu.close() : menu.open(),
              ),
            ),
          ],
        ),
        if (data == null && answer.hasError)
          MvError(
            answer.error!,
            onRetry: () => ref.invalidate(broughtOrdersProvider(asked)),
          )
        else if (data == null)
          const MvWait(height: 380)
        else if (rows.isEmpty)
          SlCard(
            children: <Widget>[
              // Asked for something, or older orders exist: it is only the filter.
              if (step != null || _text.isNotEmpty || data.any)
                SlNothing(
                  context.mv('s.ord.noneHere'),
                  hint: context.mv('s.ord.noneHereHint'),
                )
              else
                SlNothing(
                  context.mv('s.ord.none'),
                  hint: context.mv('s.ord.noneHint'),
                ),
            ],
          )
        else
          for (final order in rows)
            _OrderCard(order: order, onOpen: _open, key: ValueKey(order.id)),
        if (_error != null) MvError(_error!),
        if (next != null)
          SlButton(
            context.mv('s.ord.more'),
            big: true,
            busy: _busy,
            onPressed: () => unawaited(_older(asked, next)),
          ),
        if (may)
          SlButton(
            context.mv('s.ord.add'),
            key: const ValueKey<String>('orders-add'),
            tone: SlTone.tint,
            big: true,
            onPressed: () => unawaited(_open(const AddOrderScreen())),
          ),
        Text(context.mv('s.ord.foot'), style: slHint),
      ],
    );
  }
}

/// The steps as chips with their numbers.
class _Steps extends StatelessWidget {
  const _Steps({required this.at, required this.data, required this.onTap});

  final String? at;
  final BroughtOrders? data;
  final ValueChanged<String?> onTap;

  @override
  Widget build(BuildContext context) => DecoratedBox(
    decoration: const BoxDecoration(
      color: Colors.white,
      border: Border(bottom: BorderSide(color: slLine)),
    ),
    child: SingleChildScrollView(
      scrollDirection: Axis.horizontal,
      padding: const EdgeInsets.symmetric(horizontal: slPage, vertical: 10),
      child: Row(
        children: <Widget>[
          for (final step in <String?>[null, ...orderSteps]) ...<Widget>[
            if (step != null) const SizedBox(width: 7),
            SlChip(
              <String>[
                context.mv(step == null ? 's.ord.all' : 's.ord.short.$step'),
                if (data != null)
                  context.digits(step == null ? data!.all : data!.counts[step]),
              ].join(' '),
              key: ValueKey<String>('step-${step ?? 'all'}'),
              on: step == at,
              onTap: () => onTap(step),
            ),
          ],
        ],
      ),
    ),
  );
}

String orderStepWord(BuildContext context, String step) => context.mv(
  step == 'confirm' || step == 'ship' ? 's.ord.pill.$step' : 's.ord.is.$step',
);

SlPillTone _tone(String step) => switch (step) {
  'confirm' => SlPillTone.wait,
  'ship' => SlPillTone.tint,
  'delivered' => SlPillTone.good,
  'returned' => SlPillTone.bad,
  _ => SlPillTone.plain,
};

String _pieces(BuildContext context, BroughtOrder order) => <String>[
  if (order.quantity > 1)
    context.mv('s.ord.times', <String, Object?>{'n': order.quantity}),
  if (order.more > 0)
    context.mv('s.ord.andMore', <String, Object?>{'n': order.more}),
].join(', ');

class _OrderCard extends ConsumerWidget {
  const _OrderCard({required this.order, required this.onOpen, super.key});

  final BroughtOrder order;
  final Future<void> Function(Widget page) onOpen;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final profile = ref.watch(authControllerProvider).profile;
    final earns = order.commissionPaisa;
    final who = <String, Object?>{
      'name': order.by,
      'sum': context.taka(earns ?? 0),
    };
    final pieces = _pieces(context, order);
    final button = switch (order.step) {
      'confirm' when profile?.can('order.write') ?? false => SlButton.main(
        context.mv('s.ord.do.call'),
        key: ValueKey<String>('call-${order.id}'),
        icon: Icons.call_outlined,
        onPressed: () => unawaited(onOpen(CallBuyerScreen(order: order))),
      ),
      'ship' when profile?.can('order.book') ?? false => SlButton(
        context.mv('s.ord.do.send'),
        key: ValueKey<String>('send-${order.id}'),
        tone: SlTone.tint,
        onPressed: () => unawaited(onOpen(SendOrderScreen(order: order))),
      ),
      _ => SlButton(
        context.mv('s.ord.do.open'),
        onPressed: () => unawaited(onOpen(BroughtOrderScreen(order: order))),
      ),
    };
    return SlCard(
      onTap: () => unawaited(onOpen(BroughtOrderScreen(order: order))),
      children: <Widget>[
        Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            SlPicture(name: order.product, url: order.photo, size: 54),
            const SizedBox(width: 11),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: <Widget>[
                  Row(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: <Widget>[
                      Expanded(child: Text(order.product, style: slStrong)),
                      const SizedBox(width: 8),
                      Text(context.taka(order.pricePaisa), style: slStrong),
                    ],
                  ),
                  if (pieces.isNotEmpty) Text(pieces, style: slHint),
                  Text(
                    <String>[
                      order.buyer ?? context.digits(order.phone),
                      if (order.place.isNotEmpty) order.place,
                    ].join(', '),
                    style: slHint,
                  ),
                  Text(
                    context.mv(
                      earns == null
                          ? 's.ord.broughtOnly'
                          : earns == 0
                          ? 's.ord.broughtNone'
                          : 's.ord.brought',
                      who,
                    ),
                    style: slHint.copyWith(color: slBrandInk),
                  ),
                ],
              ),
            ),
          ],
        ),
        const Divider(height: 1, color: slLine),
        Row(
          children: <Widget>[
            Expanded(
              child: Align(
                alignment: AlignmentDirectional.centerStart,
                child: SlPill(
                  orderStepWord(context, order.step),
                  tone: _tone(order.step),
                ),
              ),
            ),
            const SizedBox(width: 8),
            button,
          ],
        ),
      ],
    );
  }
}

/// The product, the number and the price at the head of an order's page.
class _What extends StatelessWidget {
  const _What(this.order);

  final BroughtOrder order;

  @override
  Widget build(BuildContext context) => SlLine(
    lead: SlPicture(name: order.product, url: order.photo, size: 54),
    title: order.product,
    sub: <String>[
      context.digits(order.number),
      _pieces(context, order),
    ].where((part) => part.isNotEmpty).join(', '),
    sum: context.taka(order.pricePaisa),
  );
}

/// Runs one answer about an order and closes the page when it was taken.
mixin _Answers<T extends ConsumerStatefulWidget> on ConsumerState<T> {
  bool busy = false;
  Object? error;

  Future<void> answer(Future<void> Function() work) async {
    setState(() {
      busy = true;
      error = null;
    });
    try {
      await work();
      if (mounted) Navigator.of(context).pop(true);
    } on Object catch (caught) {
      if (mounted) setState(() => error = caught);
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }
}

/// Call first, then confirm or cancel. The full number is asked for once; the API logs it.
class CallBuyerScreen extends ConsumerStatefulWidget {
  const CallBuyerScreen({required this.order, super.key});

  final BroughtOrder order;

  @override
  ConsumerState<CallBuyerScreen> createState() => _CallBuyerScreenState();
}

class _CallBuyerScreenState extends ConsumerState<CallBuyerScreen>
    with _Answers {
  String? _phone;
  bool _asking = false;
  bool _refusing = false;

  Future<void> _call() async {
    setState(() {
      _asking = true;
      error = null;
    });
    try {
      final phone = _phone ??= await ref
          .read(customersRepositoryProvider)
          .revealPhone(
            widget.order.customerId!,
            reason: 'Call first, order ${widget.order.number}',
          );
      await ref.read(dialerProvider)(phone);
    } on Object catch (caught) {
      error = caught;
    } finally {
      if (mounted) setState(() => _asking = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final order = widget.order;
    final repository = ref.read(sellerOrdersRepositoryProvider);
    final mayCall =
        order.customerId != null &&
        (ref.watch(authControllerProvider).profile?.can('customer.export') ??
            false);
    final phone = _phone;
    final reason = context.mv('s.ord.call.reason');
    return SellerPage(
      key: const ValueKey<String>('call-buyer'),
      title: context.mv('s.ord.call.title', <String, Object?>{
        'name': order.buyer ?? context.mv('s.ord.call.buyer'),
      }),
      children: <Widget>[
        SlCard(
          children: <Widget>[
            _What(order),
            const Divider(height: 1, color: slLine),
            SlSum(
              context.mv('s.ord.call.number'),
              context.digits(
                phone == null
                    ? order.phone
                    : phoneText(phone.replaceFirst(RegExp(r'^\+?88'), '')),
              ),
            ),
            if (order.place.isNotEmpty)
              SlSum(context.mv('s.ord.col.place'), order.place),
          ],
        ),
        Text(context.mv('s.ord.call.why'), style: slText),
        if (mayCall)
          SlButton(
            context.mv('s.ord.call.go'),
            key: const ValueKey<String>('call-now'),
            big: true,
            busy: _asking,
            icon: Icons.call_outlined,
            onPressed: () => unawaited(_call()),
          )
        else
          Text(context.mv('s.ord.call.locked'), style: slHint),
        if (error != null) SlNote(errorText(error!), tone: SlNoteTone.bad),
        if (_refusing)
          SlCard(
            tint: true,
            children: <Widget>[
              Text(context.mv('s.ord.call.noSure'), style: slText),
              SlButton(
                context.mv('s.ord.call.keep'),
                big: true,
                onPressed: () => setState(() => _refusing = false),
              ),
              SlButton.main(
                context.mv('s.ord.call.noGo'),
                key: const ValueKey<String>('call-cancel'),
                big: true,
                busy: busy,
                onPressed: () => unawaited(
                  answer(
                    () => repository.say(order.id, 'CANCELLED', reason: reason),
                  ),
                ),
              ),
            ],
          )
        else ...<Widget>[
          SlButton.main(
            context.mv('s.ord.call.yes'),
            key: const ValueKey<String>('call-yes'),
            big: true,
            busy: busy,
            onPressed: () =>
                unawaited(answer(() => repository.say(order.id, 'CONFIRMED'))),
          ),
          SlButton(
            context.mv('s.ord.call.no'),
            big: true,
            onPressed: () => setState(() => _refusing = true),
          ),
        ],
      ],
    );
  }
}

/// Send: book a connected courier, or send it by hand and close it later.
class SendOrderScreen extends ConsumerStatefulWidget {
  const SendOrderScreen({required this.order, super.key});

  final BroughtOrder order;

  @override
  ConsumerState<SendOrderScreen> createState() => _SendOrderScreenState();
}

class _SendOrderScreenState extends ConsumerState<SendOrderScreen>
    with _Answers {
  final _tracking = TextEditingController();
  bool _hand = false;
  bool _opening = false;

  @override
  void dispose() {
    _tracking.dispose();
    super.dispose();
  }

  /// The Workstation's own booking: one logic for both apps (D20).
  Future<void> _book() async {
    setState(() {
      _opening = true;
      error = null;
    });
    try {
      final order = await ref
          .read(ordersRepositoryProvider)
          .get(widget.order.id);
      if (!mounted) return;
      final booked = await CourierBookingSheet.show(context, order: order);
      if (booked != null && mounted) Navigator.of(context).pop(true);
    } on Object catch (caught) {
      error = caught;
    } finally {
      if (mounted) setState(() => _opening = false);
    }
  }

  @override
  Widget build(BuildContext context) => SellerPage(
    key: const ValueKey<String>('send-order'),
    title: context.mv('s.ord.send.title', <String, Object?>{
      'n': context.digits(widget.order.number),
    }),
    children: <Widget>[
      SlCard(children: <Widget>[_What(widget.order)]),
      SlPick(
        title: context.mv('oc.byCourier'),
        sub: context.mv('oc.byCourierHint'),
        on: !_hand,
        onTap: () => setState(() => _hand = false),
      ),
      SlPick(
        title: context.mv('oc.byHand'),
        sub: context.mv('oc.byHandHint'),
        on: _hand,
        onTap: () => setState(() => _hand = true),
      ),
      if (_hand)
        SlField(
          name: context.mv('oc.tracking'),
          controller: _tracking,
          maxLength: 120,
        ),
      if (error != null) SlNote(errorText(error!), tone: SlNoteTone.bad),
      SlButton.main(
        context.mv(_hand ? 'oc.recordShipped' : 's.ord.do.send'),
        key: const ValueKey<String>('send-go'),
        big: true,
        busy: busy || _opening,
        onPressed: () => unawaited(
          _hand
              ? answer(
                  () => ref
                      .read(sellerOrdersRepositoryProvider)
                      .sendByHand(widget.order.id, _tracking.text.trim()),
                )
              : _book(),
        ),
      ),
    ],
  );
}

/// One order: who, where, the parcel, and what its creator earns and why.
class BroughtOrderScreen extends ConsumerStatefulWidget {
  const BroughtOrderScreen({required this.order, super.key});

  final BroughtOrder order;

  @override
  ConsumerState<BroughtOrderScreen> createState() => _BroughtOrderScreenState();
}

class _BroughtOrderScreenState extends ConsumerState<BroughtOrderScreen>
    with _Answers {
  Future<void> _then(Widget page) async {
    final changed = await openSeller<bool>(context, page);
    if ((changed ?? false) && mounted) Navigator.of(context).pop(true);
  }

  @override
  Widget build(BuildContext context) {
    final order = widget.order;
    final profile = ref.watch(authControllerProvider).profile;
    final repository = ref.read(sellerOrdersRepositoryProvider);
    final book = profile?.can('order.book') ?? false;
    return SellerPage(
      key: const ValueKey<String>('order-page'),
      title: context.digits(order.number),
      children: <Widget>[
        SlCard(
          children: <Widget>[
            _What(order),
            Align(
              alignment: AlignmentDirectional.centerStart,
              child: SlPill(
                orderStepWord(context, order.step),
                tone: _tone(order.step),
              ),
            ),
            const Divider(height: 1, color: slLine),
            for (final (key, value) in <(String, String)>[
              (
                's.ord.col.buyer',
                <String>[
                  if (order.buyer != null) order.buyer!,
                  if (order.phone.isNotEmpty) context.digits(order.phone),
                ].join(', '),
              ),
              ('s.ord.col.place', order.place),
              (
                's.ord.col.date',
                order.madeAt == null ? '' : context.moment(order.madeAt!),
              ),
              ('s.ord.cod', context.taka(order.codPaisa)),
              (
                's.ord.parcel',
                <String>[
                  if (order.courier != null && order.courier != 'manual')
                    order.courier!,
                  if (order.tracking != null) context.digits(order.tracking),
                ].join(', '),
              ),
            ])
              if (value.isNotEmpty) SlSum(context.mv(key), value),
          ],
        ),
        OrderCreatorLine(orderId: order.id),
        if (error != null) SlNote(errorText(error!), tone: SlNoteTone.bad),
        if (order.step == 'confirm' && (profile?.can('order.write') ?? false))
          SlButton.main(
            context.mv('s.ord.do.call'),
            big: true,
            onPressed: () => unawaited(_then(CallBuyerScreen(order: order))),
          ),
        if (order.step == 'ship' && book)
          SlButton.main(
            context.mv('s.ord.do.send'),
            big: true,
            onPressed: () => unawaited(_then(SendOrderScreen(order: order))),
          ),
        if (order.byHand && book) ...<Widget>[
          SlButton.main(
            context.mv('s.ord.do.delivered'),
            key: const ValueKey<String>('order-delivered'),
            big: true,
            busy: busy,
            onPressed: () => unawaited(
              answer(() => repository.finish(order.id, 'DELIVERED')),
            ),
          ),
          SlButton(
            context.mv('s.ord.do.returned'),
            big: true,
            onPressed: busy
                ? null
                : () => unawaited(
                    answer(() => repository.finish(order.id, 'RETURNED')),
                  ),
          ),
        ],
        SlLink(
          context.mv('s.ord.inWork'),
          onPressed: opensSeller(
            context,
            () => OrderDetailScreen(orderId: order.id),
          ),
        ),
      ],
    );
  }
}

final _liveListingsProvider = FutureProvider.autoDispose<List<Json>>(
  (ref) async => <Json>[
    for (final row in jsonRows(
      (await ref.watch(apiClientProvider).get('/market/listings'))['items'],
    ))
      if (row['status'] == 'ACTIVE' || row['status'] == 'PAUSED') row,
  ],
);

/// An order for a buyer who gave a creator's code: the shop's own order, with that code.
class AddOrderScreen extends ConsumerStatefulWidget {
  const AddOrderScreen({super.key});

  @override
  ConsumerState<AddOrderScreen> createState() => _AddOrderScreenState();
}

class _AddOrderScreenState extends ConsumerState<AddOrderScreen> with _Answers {
  static const List<(String key, String label)> _fields = <(String, String)>[
    ('code', 'oc.code'),
    ('quantity', 'oc.qty'),
    ('name', 'oc.customerName'),
    ('phone', 'oc.customerPhone'),
    ('address', 'oc.address'),
    ('district', 'oc.district'),
  ];

  late final Map<String, TextEditingController> _form =
      <String, TextEditingController>{
        for (final (key, _) in _fields)
          key: TextEditingController(text: key == 'quantity' ? '1' : ''),
      };
  String? _listing;

  @override
  void dispose() {
    for (final field in _form.values) {
      field.dispose();
    }
    super.dispose();
  }

  String _of(String key) => _form[key]!.text.trim();

  @override
  Widget build(BuildContext context) {
    final listings = ref.watch(_liveListingsProvider);
    final live = listings.valueOrNull ?? const <Json>[];
    final picked = live.where((row) => row['id'] == _listing).firstOrNull;
    final full =
        picked != null &&
        <String>[
          'code',
          'name',
          'phone',
          'address',
        ].every((key) => _of(key).isNotEmpty);
    String title(Json row) =>
        ((context.bangla ? row['title_bn'] : null) ?? row['title_en'] ?? '')
            as String;
    return SellerPage(
      title: context.mv('s.ord.addTitle'),
      children: <Widget>[
        Text(context.mv('s.ord.addHint'), style: slHint),
        SlCard(
          children: <Widget>[
            Text(context.mv('s.ord.col.product'), style: slStrong),
            if (listings.isLoading)
              const MvWait(height: 48)
            else
              DropdownButtonFormField<String>(
                key: const ValueKey<String>('add-product'),
                initialValue: _listing,
                isExpanded: true,
                decoration: slInput(),
                items: <DropdownMenuItem<String>>[
                  for (final row in live)
                    DropdownMenuItem<String>(
                      value: row['id'] as String,
                      child: Text(
                        '${title(row)}, ${context.taka((row['display_price_paisa'] as num?)?.toInt() ?? 0)}',
                        overflow: TextOverflow.ellipsis,
                      ),
                    ),
                ],
                onChanged: (id) => setState(() => _listing = id),
              ),
            for (final (key, label) in _fields)
              SlField(
                name: context.mv(label),
                controller: _form[key]!,
                capital: key == 'code',
                keyboard: switch (key) {
                  'quantity' => TextInputType.number,
                  'phone' => TextInputType.phone,
                  _ => TextInputType.text,
                },
                maxLength: switch (key) {
                  'address' => 300,
                  'name' => 120,
                  'quantity' => 2,
                  'phone' => 20,
                  _ => 80,
                },
                onChanged: (_) => setState(() {}),
              ),
          ],
        ),
        if (error != null) SlNote(errorText(error!), tone: SlNoteTone.bad),
        SlButton.main(
          context.mv('oc.addSubmit'),
          big: true,
          busy: busy,
          onPressed: full
              ? () => unawaited(
                  answer(
                    () => ref
                        .read(apiClientProvider)
                        .post(
                          '/orders',
                          body: <String, dynamic>{
                            'phone': plainDigits(_of('phone')),
                            'customer_name': _of('name'),
                            'address': _of('address'),
                            if (_of('district').isNotEmpty)
                              'district': _of('district'),
                            'items': <Json>[
                              <String, dynamic>{
                                'product_id': picked['product_id'],
                                'quantity':
                                    int.tryParse(
                                      plainDigits(_of('quantity')),
                                    )?.clamp(1, 99) ??
                                    1,
                                'unit_price_paisa':
                                    picked['display_price_paisa'],
                              },
                            ],
                            'creator_code': _of('code'),
                          },
                        ),
                  ),
                )
              : null,
        ),
      ],
    );
  }
}
