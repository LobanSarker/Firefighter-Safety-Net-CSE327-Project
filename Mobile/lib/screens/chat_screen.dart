// Chat with the fire station (guards and owners) or with the sites (station officers).
//
// ChatListTab   one row per conversation (one per site), newest first
// ChatScreen    one conversation: messages and a box to write a new one
//
// The conversations arrive with the regular state refresh every few seconds
// (AppState.chats), so new messages from the website appear here on their own.
import 'package:material_ui/material_ui.dart';

import '../app_state.dart';
import '../data.dart';
import '../theme.dart';
import '../widgets.dart';

class ChatListTab extends StatelessWidget {
  const ChatListTab({super.key});

  @override
  Widget build(BuildContext context) {
    final app = context.app;
    final p = Palette.of(context);
    final officer = app.user?.role == Role.officer;
    if (app.chats.isEmpty) {
      return ListView(
        padding: pagePadding(context),
        children: [
          EmptyState(
            icon: Icons.chat_bubble_outline,
            title: context.t('No conversations yet'),
            text: context.t('A site needs to be approved before it can chat with its fire station.'),
          ),
        ],
      );
    }
    return ListView(
      padding: pagePadding(context),
      children: [
        SectionTitle(context.t(officer ? 'Sites your station serves' : 'Your fire station')),
        for (var i = 0; i < app.chats.length; i++)
          FadeIn(
            index: i,
            child: Card(
              clipBehavior: Clip.antiAlias,
              child: ListTile(
                leading: IconBadge(officer ? Icons.apartment_outlined : Icons.local_fire_department_outlined,
                    officer ? p.fire : p.navy),
                // Officers pick a site; guards and owners see the station they talk to.
                title: Text(
                  officer || app.chats[i].station.isEmpty ? app.chats[i].site : app.chats[i].station,
                  style: const TextStyle(fontWeight: FontWeight.w700),
                ),
                subtitle: Text(
                  _preview(context, app.chats[i]),
                  maxLines: 2,
                  overflow: TextOverflow.ellipsis,
                ),
                trailing: app.chats[i].waiting ? Pill(context.t('New'), p.fire, solid: true) : null,
                onTap: () => Navigator.of(context).push(
                  MaterialPageRoute<void>(builder: (_) => ChatScreen(siteId: app.chats[i].siteId)),
                ),
              ),
            ),
          ),
      ],
    );
  }

  /// "About: Sunrise School · You: on our way" (the site line only for guards and owners).
  String _preview(BuildContext context, ChatThread chat) {
    final officer = context.app.user?.role == Role.officer;
    final about = officer ? chat.address : '${context.t('About')}: ${chat.site}';
    final last = chat.last;
    if (last == null) return '$about\n${context.t('No messages yet. Say hello.')}';
    final who = last.mine ? context.t('You') : last.author;
    return '$about\n$who: ${last.body}';
  }
}

class ChatScreen extends StatefulWidget {
  const ChatScreen({super.key, required this.siteId});
  final int siteId;

  @override
  State<ChatScreen> createState() => _ChatScreenState();
}

class _ChatScreenState extends State<ChatScreen> {
  final _text = TextEditingController();
  bool _sending = false;

  @override
  void dispose() {
    _text.dispose();
    super.dispose();
  }

  Future<void> _send() async {
    final text = _text.text.trim();
    if (text.isEmpty || _sending) return;
    setState(() => _sending = true);
    final error = await context.appRead.sendChatMessage(widget.siteId, text);
    if (!mounted) return;
    setState(() => _sending = false);
    if (error == null) {
      _text.clear(); // keep the text when sending failed, so it can be sent again
    } else {
      showMessage(context, error);
    }
  }

  @override
  Widget build(BuildContext context) {
    final app = context.app;
    final chat = app.chatFor(widget.siteId);
    if (chat == null) return const Scaffold();
    final officer = app.user?.role == Role.officer;
    // Newest message at the bottom: the list is reversed so it opens scrolled down.
    final messages = chat.messages.reversed.toList();

    return Scaffold(
      appBar: AppBar(
        title: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(officer ? chat.site : (chat.station.isEmpty ? chat.site : chat.station)),
            Text(
              officer ? chat.address : '${context.t('About')}: ${chat.site}',
              style: const TextStyle(fontSize: 12, fontWeight: FontWeight.w400),
            ),
          ],
        ),
      ),
      body: Column(
        children: [
          Expanded(
            child: messages.isEmpty
                ? Center(child: Text(context.t('No messages yet. Say hello.')))
                : ListView.builder(
                    reverse: true,
                    padding: pagePadding(context),
                    itemCount: messages.length,
                    itemBuilder: (context, i) => _Bubble(message: messages[i]),
                  ),
          ),
          SafeArea(
            top: false,
            child: Padding(
              padding: const EdgeInsets.fromLTRB(12, 8, 12, 12),
              child: Row(
                children: [
                  Expanded(
                    child: TextField(
                      controller: _text,
                      minLines: 1,
                      maxLines: 4,
                      maxLength: 1000,
                      textInputAction: TextInputAction.send,
                      onSubmitted: (_) => _send(),
                      decoration: InputDecoration(
                        hintText: context.t('Write a message…'),
                        isDense: true,
                        counterText: '', // the limit still applies; no counter under the box
                      ),
                    ),
                  ),
                  const SizedBox(width: 8),
                  IconButton.filled(
                    onPressed: _sending ? null : _send,
                    icon: const Icon(Icons.send),
                    tooltip: context.t('Send'),
                  ),
                ],
              ),
            ),
          ),
        ],
      ),
    );
  }
}

/// One message: mine on the right in orange, the other side on the left.
class _Bubble extends StatelessWidget {
  const _Bubble({required this.message});
  final ChatMessage message;

  @override
  Widget build(BuildContext context) {
    final p = Palette.of(context);
    final mine = message.mine;
    final colour = mine ? p.fire : (message.fromStation ? p.navy : p.muted);
    final side = context.t(message.fromStation ? 'Fire station' : 'Site');
    return Align(
      alignment: mine ? Alignment.centerRight : Alignment.centerLeft,
      child: ConstrainedBox(
        constraints: BoxConstraints(maxWidth: MediaQuery.sizeOf(context).width * 0.8),
        child: Container(
          margin: const EdgeInsets.symmetric(vertical: 4),
          padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
          decoration: BoxDecoration(
            color: colour.withValues(alpha: 0.12),
            border: Border.all(color: colour.withValues(alpha: 0.35)),
            borderRadius: BorderRadius.only(
              topLeft: const Radius.circular(14),
              topRight: const Radius.circular(14),
              bottomLeft: Radius.circular(mine ? 14 : 4),
              bottomRight: Radius.circular(mine ? 4 : 14),
            ),
          ),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text('${message.author} · $side · ${message.time}', style: TextStyle(fontSize: 11, color: p.muted)),
              const SizedBox(height: 2),
              Text(message.body),
            ],
          ),
        ),
      ),
    );
  }
}
