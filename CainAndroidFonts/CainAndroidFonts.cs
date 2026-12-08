using System;
using System.Collections.Generic;
using System.Globalization;
using System.Reflection;
using System.Text;
using Microsoft.Xna.Framework;
using Microsoft.Xna.Framework.Graphics;
using ReLogic.Content;
using ReLogic.Graphics;
using Terraria;
using Terraria.GameContent;
using Terraria.ModLoader;
using Terraria.UI.Chat;

namespace CainAndroidFonts;

public class CainAndroidFonts : Mod
{
    private Asset<DynamicSpriteFont> original;
    private Asset<DynamicSpriteFont> replacement;
    private static DynamicSpriteFont activeFont;
    private static Node root;
    private sealed class Node
    {
        internal readonly Dictionary<char, Node> Next = new();
        internal char Slot;
    }

    // UTF-16 trie; supports longest ligature match and optional VS16 inside sequences.
    private static void InitMap()
    {
        root = new Node();
        foreach (string raw in EmojiMapData.Rows.Split('\n'))
        {
            string row = raw.Trim();
            if (row.Length == 0) continue;
            string[] pair = row.Split('=');
            Node node = root;
            foreach (string hex in pair[0].Split(' '))
            {
                int cp = int.Parse(hex, NumberStyles.HexNumber, CultureInfo.InvariantCulture);
                foreach (char unit in char.ConvertFromUtf32(cp))
                {
                    if (!node.Next.TryGetValue(unit, out Node child))
                        node.Next[unit] = child = new Node();
                    node = child;
                }
            }
            node.Slot = (char)int.Parse(pair[1], NumberStyles.HexNumber, CultureInfo.InvariantCulture);
        }
    }

    private static string Map(string text)
    {
        if (string.IsNullOrEmpty(text) || root == null) return text;
        StringBuilder result = null;
        int copied = 0;
        for (int i = 0; i < text.Length;)
        {
            if (!root.Next.TryGetValue(text[i], out Node node)) { i++; continue; }
            int j = i + 1, best = node.Slot != '\0' ? j : -1;
            char slot = node.Slot;
            while (j < text.Length)
            {
                char unit = text[j];
                if (unit == '\uFE0E') { best = -1; break; } // explicit text presentation
                if (node.Next.TryGetValue(unit, out Node child)) { node = child; j++; }
                else if (unit == '\uFE0F') { j++; }
                else break;
                if (node.Slot != '\0') { best = j; slot = node.Slot; }
            }
            if (best <= i) { i++; continue; }
            result ??= new StringBuilder(text.Length);
            result.Append(text, copied, i - copied).Append(slot);
            copied = i = best;
        }
        if (result == null) return text;
        return result.Append(text, copied, text.Length - copied).ToString();
    }

    private static string MapFor(DynamicSpriteFont font, string text) =>
        object.ReferenceEquals(activeFont, font) ? Map(text) : text;

    // The original sign text remains untouched; wrap receives a temporary display string.
    private delegate List<List<TextSnippet>> OrigWrap(string text, Color c, DynamicSpriteFont font, int width, int lines);
    private delegate List<List<TextSnippet>> OrigWrapFloat(string text, Color c, DynamicSpriteFont font, float width, int lines);
    private static List<List<TextSnippet>> Wrap(OrigWrap orig, string text, Color c, DynamicSpriteFont font, int width, int lines) => orig(MapFor(font, text), c, font, width, lines);
    private static List<List<TextSnippet>> WrapFloat(OrigWrapFloat orig, string text, Color c, DynamicSpriteFont font, float width, int lines) => orig(MapFor(font, text), c, font, width, lines);
    private delegate Vector2 OrigMeasure(DynamicSpriteFont self, string text);
    private static Vector2 Measure(OrigMeasure orig, DynamicSpriteFont self, string text) => orig(self, MapFor(self, text));
    private delegate void OrigDraw(DynamicSpriteFont self, string text, SpriteBatch batch, Vector2 position, Color color, float rotation, Vector2 origin, ref Vector2 scale, SpriteEffects effects, float depth);
    private static void Draw(OrigDraw orig, DynamicSpriteFont self, string text, SpriteBatch batch, Vector2 position, Color color, float rotation, Vector2 origin, ref Vector2 scale, SpriteEffects effects, float depth) => orig(self, MapFor(self, text), batch, position, color, rotation, origin, ref scale, effects, depth);
    private delegate void OrigDrawValue(DynamicSpriteFont self, string text, SpriteBatch batch, Vector2 position, Color color, float rotation, Vector2 origin, Vector2 scale, SpriteEffects effects, float depth);
    private static void DrawValue(OrigDrawValue orig, DynamicSpriteFont self, string text, SpriteBatch batch, Vector2 position, Color color, float rotation, Vector2 origin, Vector2 scale, SpriteEffects effects, float depth) => orig(self, MapFor(self, text), batch, position, color, rotation, origin, scale, effects, depth);

    private static MethodInfo Find(Type owner, string name, params Type[] types) => owner.GetMethod(name, BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.Static | BindingFlags.Instance, null, types, null);
    private bool TryHook(MethodInfo method, Delegate hook, Type expectedReturn, string label)
    {
        if (method == null || method.ReturnType != expectedReturn)
        {
            Logger.Warn("Emoji: unavailable hook " + label);
            return false;
        }
        try { MonoModHooks.Add(method, hook); Logger.Info("Emoji hook active: " + label); return true; }
        catch (Exception ex) { Logger.Warn("Emoji hook failed: " + label + ": " + ex.Message); return false; }
    }

    public override void Load()
    {
        if (Main.dedServ) return;
        InitMap();
        replacement = Assets.Request<DynamicSpriteFont>("Fonts/Mouse_Text", AssetRequestMode.ImmediateLoad);
        original = FontAssets.MouseText;
        activeFont = replacement.Value;
        FontAssets.MouseText = replacement;
        var wrap = Find(typeof(Utils), "WordwrapStringSmart", typeof(string), typeof(Color), typeof(DynamicSpriteFont), typeof(int), typeof(int));
        bool w = wrap != null
            ? TryHook(wrap, (Func<OrigWrap,string,Color,DynamicSpriteFont,int,int,List<List<TextSnippet>>>)Wrap, typeof(List<List<TextSnippet>>), "WordwrapStringSmart/int")
            : TryHook(Find(typeof(Utils), "WordwrapStringSmart", typeof(string), typeof(Color), typeof(DynamicSpriteFont), typeof(float), typeof(int)), (Func<OrigWrapFloat,string,Color,DynamicSpriteFont,float,int,List<List<TextSnippet>>>)WrapFloat, typeof(List<List<TextSnippet>>), "WordwrapStringSmart/float");
        bool m = TryHook(Find(typeof(DynamicSpriteFont), "MeasureString", typeof(string)), (Func<OrigMeasure,DynamicSpriteFont,string,Vector2>)Measure, typeof(Vector2), "MeasureString/string");
        Type[] signature = {typeof(string),typeof(SpriteBatch),typeof(Vector2),typeof(Color),typeof(float),typeof(Vector2),typeof(Vector2).MakeByRefType(),typeof(SpriteEffects),typeof(float)};
        var draw = Find(typeof(DynamicSpriteFont), "InternalDraw", signature);
        bool d;
        if (draw != null) d = TryHook(draw, (DrawHook)Draw, typeof(void), "InternalDraw/ref");
        else { signature[6] = typeof(Vector2); d = TryHook(Find(typeof(DynamicSpriteFont), "InternalDraw", signature), (DrawValueHook)DrawValue, typeof(void), "InternalDraw/value"); }
        Logger.Info($"Android Fonts 0.2: wrap={w}, measure={m}, draw={d}, line={activeFont.LineSpacing}");
    }
    private delegate void DrawHook(OrigDraw orig, DynamicSpriteFont self, string text, SpriteBatch batch, Vector2 position, Color color, float rotation, Vector2 origin, ref Vector2 scale, SpriteEffects effects, float depth);
    private delegate void DrawValueHook(OrigDrawValue orig, DynamicSpriteFont self, string text, SpriteBatch batch, Vector2 position, Color color, float rotation, Vector2 origin, Vector2 scale, SpriteEffects effects, float depth);

    public override void Unload()
    {
        if (original != null && object.ReferenceEquals(FontAssets.MouseText, replacement)) FontAssets.MouseText = original;
        activeFont = null;
        root = null;
        original = null;
        replacement = null;
        // tModLoader automatically removes hooks registered with MonoModHooks.Add.
    }
}
