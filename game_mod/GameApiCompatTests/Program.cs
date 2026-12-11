using MegaCrit.Sts2.Core.Combat;
using MegaCrit.Sts2.Core.Entities.Cards;
using MegaCrit.Sts2.Core.Entities.FoolArrows;
using MegaCrit.Sts2.Core.Entities.Players;
using MegaCrit.Sts2.Core.Models.Powers;
using NekoComm.Game;

int assertions = 0;
void Check(bool condition, string message)
{
    assertions++;
    if (!condition) throw new Exception(message);
}
var card = new MegaCrit.Sts2.Core.Models.CardModel();
GameApiCompat.UpgradeInternal(card);
Check(card.UpgradeCount == 1, "upgrade uses the runtime signature exactly once");
Check(!card.Silent, "upgrade preserves the non-silent default");
var arrow = new ArrowSlot();
Check(!GameApiCompat.ArrowDestroyAfterImpaled(arrow), "unmarked arrow must survive");
Check(!GameApiCompat.IsDestroyedArrow(ArrowStatus.Away), "away is not destroyed");
Check(!GameApiCompat.IsDestroyedArrow(ArrowStatus.Retrieved), "retrieved is not destroyed");
Check(!GameApiCompat.IsFreeCardPower(new FreeAttackPower()), "typed free power is not general free power");
#if LEGACY_API
Check(GameApiCompat.SupportsArrowDestruction, "pinned game supports destruction");
arrow.DestroyAfterImpaled = true;
Check(GameApiCompat.ArrowDestroyAfterImpaled(arrow), "preserve pinned destroy flag");
Check(GameApiCompat.IsDestroyedArrow(ArrowStatus.Destroyed), "recognize pinned enum");
Check(GameApiCompat.DestroyedArrowStatus == ArrowStatus.Destroyed, "preserve numeric enum value");
Check(GameApiCompat.IsFreeCardPower(new FreeCardPower()), "preserve pinned free-card power");
#else
Check(!GameApiCompat.SupportsArrowDestruction, "installed API cannot destroy arrows");
Check(!GameApiCompat.IsDestroyedArrow((ArrowStatus)15), "sentinel must not be a real destroyed arrow");
#endif
var me = new Player();
var teammate = new Player();
var history = CombatManager.Instance.History;
Check(GameApiCompat.MelodyCardsPlayedThisTurn(me) == 0, "empty history");
Entry Play(Player who, int turn, params CardTag[] tags)
{
    var play = new CardPlay { Player = who };
    play.Card.Tags.UnionWith(tags);
    return new Entry { CardPlay = play, Turn = turn };
}
var multi = Play(me, 2, CardTag.Wah, CardTag.Cho);
history.CardPlaysFinished.Add(multi);
Check(GameApiCompat.MelodyCardsPlayedThisTurn(me) == 1, "multi-tag card counts once");
history.CardPlaysFinished.Add(multi);
Check(GameApiCompat.MelodyCardsPlayedThisTurn(me) == 2, "replay counts again");
history.CardPlaysFinished.Add(Play(teammate, 2, CardTag.Ki));
history.CardPlaysFinished.Add(Play(me, 1, CardTag.Ki));
history.CardPlaysFinished.Add(Play(me, 2, CardTag.Shoot));
history.CardPlaysStarted.Add(Play(me, 2, CardTag.Ki));
Check(GameApiCompat.MelodyCardsPlayedThisTurn(me) == 2,
    "exclude teammate, previous turn, non-melody and unfinished plays");
history.CardPlaysFinished.Add(Play(me, 2, CardTag.Ki));
Check(GameApiCompat.MelodyCardsPlayedThisTurn(me) == 3, "all melody tags recognized");
var run = new MegaCrit.Sts2.Core.Runs.RunState();
var target = new MegaCrit.Sts2.Core.Entities.Creatures.Creature();
var dealer = new MegaCrit.Sts2.Core.Entities.Creatures.Creature();
var hp = GameApiCompat.ModifyHpLost(run, null, target, 9m,
    MegaCrit.Sts2.Core.ValueProps.ValueProp.Move, dealer, card,
    MegaCrit.Sts2.Core.Hooks.HpLossHookPhase.BeforeOsty, out var modifiers);
Check(hp == 4.5m, "hook result preserves decimal precision");
Check(MegaCrit.Sts2.Core.Hooks.Hook.Calls == 1, "hook invoked exactly once");
Check(modifiers.Single() == MegaCrit.Sts2.Core.Hooks.Hook.Modifier, "out modifiers preserved");
Check(MegaCrit.Sts2.Core.Hooks.Hook.Phase == MegaCrit.Sts2.Core.Hooks.HpLossHookPhase.BeforeOsty, "phase forwarded");
Check(MegaCrit.Sts2.Core.Hooks.Hook.Arguments.SequenceEqual(new object?[] {
    run, null, target, MegaCrit.Sts2.Core.ValueProps.ValueProp.Move, dealer, card }), "arguments forwarded intact");
#if !LEGACY_API
Check(MegaCrit.Sts2.Core.Hooks.Hook.Timing == MegaCrit.Sts2.Core.Entities.Creatures.DamagePreviewTiming.None,
    "observation uses actual-damage timing, not poison preview");
#endif
var held = MegaCrit.Sts2.Core.Commands.MelodyCmd.Held;
held[me] = [CardTag.Wah, CardTag.Cho, CardTag.Ki];
held[teammate] = [CardTag.Ki];
Check(GameApiCompat.HasWahMelody(me) && GameApiCompat.HasChoMelody(me) && GameApiCompat.HasKiMelody(me), "all melody delegates bind");
Check(GameApiCompat.MelodyCount(me) == 3, "melody count delegates bind");
held[me].Clear();
Check(!GameApiCompat.HasWahMelody(me) && !GameApiCompat.HasChoMelody(me) && !GameApiCompat.HasKiMelody(me), "reset is reflected despite historical plays");
Check(GameApiCompat.MelodyCount(me) == 0, "reset clears held count");
Check(GameApiCompat.MelodyCardsPlayedThisTurn(me) == 3, "reset does not erase finished-play feature");
Check(GameApiCompat.HasKiMelody(teammate), "local reset does not affect teammate");
held[me].Add(CardTag.Wah);
Check(GameApiCompat.MelodyCount(me) == 1 && GameApiCompat.HasWahMelody(me), "reacquired melody is reflected");
Console.WriteLine($"ALL PASS ({assertions} compatibility assertions)");
