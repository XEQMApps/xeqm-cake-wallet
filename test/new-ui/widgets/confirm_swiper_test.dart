import "package:cake_wallet/new-ui/widgets/confirm_swiper.dart";
import "package:flutter/material.dart";
import "package:flutter/semantics.dart";
import "package:flutter_test/flutter_test.dart";

// The swipe gesture of the send confirmation. The XEQM GUI tests confirm sends through the
// accessibility tap action instead of dragging, so the drag itself is covered here.
void main() {
  const width = 360.0;

  Future<List<int>> pump(WidgetTester tester) async {
    final confirmed = <int>[];
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(
        body: Center(
          child: SizedBox(
            width: width,
            child: ConfirmSwiper(
              key: const ValueKey("swiper"),
              swiperText: "Swipe to send",
              onConfirmed: () => confirmed.add(1),
            ),
          ),
        ),
      ),
    ));
    return confirmed;
  }

  testWidgets("a full swipe confirms once", (tester) async {
    final confirmed = await pump(tester);
    await tester.drag(find.byType(ConfirmSwiper), const Offset(width, 0));
    await tester.pumpAndSettle();
    expect(confirmed.length, 1);
  });

  testWidgets("a partial swipe does not confirm", (tester) async {
    final confirmed = await pump(tester);
    await tester.drag(find.byType(ConfirmSwiper), const Offset(width / 2, 0));
    await tester.pumpAndSettle();
    expect(confirmed, isEmpty);
  });

  testWidgets("a plain tap on the track does not confirm", (tester) async {
    final confirmed = await pump(tester);
    await tester.tap(find.byType(ConfirmSwiper));
    await tester.pumpAndSettle();
    expect(confirmed, isEmpty);
  });

  testWidgets("a swipe to the left does not confirm", (tester) async {
    final confirmed = await pump(tester);
    await tester.drag(find.byType(ConfirmSwiper), const Offset(-width, 0));
    await tester.pumpAndSettle();
    expect(confirmed, isEmpty);
  });

  testWidgets("the accessibility tap action confirms once", (tester) async {
    final handle = tester.ensureSemantics();
    final confirmed = await pump(tester);
    final node = tester.getSemantics(find.bySemanticsLabel("Swipe to send"));
    expect(node.getSemanticsData().hasAction(SemanticsAction.tap), isTrue);
    tester.binding.pipelineOwner.semanticsOwner!.performAction(node.id, SemanticsAction.tap);
    await tester.pumpAndSettle();
    expect(confirmed.length, 1);
    handle.dispose();
  });
}
