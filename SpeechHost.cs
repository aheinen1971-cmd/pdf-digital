// SPDX-License-Identifier: AGPL-3.0-only
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Speech.Synthesis;
using System.Text;
using System.Web.Script.Serialization;

internal static class SpeechHost
{
    private static readonly JavaScriptSerializer Json = new JavaScriptSerializer { MaxJsonLength = 700000 };
    private static void Reply(object value) { Console.WriteLine(Json.Serialize(value)); Console.Out.Flush(); }
    [STAThread]
    private static int Main(string[] args)
    {
        Console.SetIn(new StreamReader(Console.OpenStandardInput(), new UTF8Encoding(false)));
        Console.SetOut(new StreamWriter(Console.OpenStandardOutput(), new UTF8Encoding(false)) { AutoFlush = true });
        try
        {
            if (args.Length == 1 && args[0] == "--recognizers")
            {
                Reply(System.Speech.Recognition.SpeechRecognitionEngine.InstalledRecognizers()
                    .Select(v => v.Culture.Name).Distinct().ToArray());
                return 0;
            }
            if (args.Length == 2 && (args[0] == "--dictate" || args[0] == "--dictate-test"))
            {
                var culture = System.Globalization.CultureInfo.GetCultureInfo(args[1]);
                using (var engine = new System.Speech.Recognition.SpeechRecognitionEngine(culture))
                using (var audio = new MemoryStream())
                {
                    string language = culture.TwoLetterISOLanguageName;
                    if (language == "de" || language == "en")
                    {
                        string[] phrases = language == "de"
                            ? new [] { "Wann ist die Rechnung fällig", "Wann muss ich bezahlen", "Wie hoch ist der Gesamtbetrag",
                                       "Welche Fristen gibt es", "Wie lautet die Rechnungsnummer", "Wer ist der Absender",
                                       "Was muss ich tun", "Wann endet der Vertrag", "Wo muss ich unterschreiben" }
                            : new [] { "When is the invoice due", "When do I have to pay", "What is the total amount",
                                       "What are the deadlines", "What is the invoice number", "Who is the sender",
                                       "What do I need to do", "When does the contract end", "Where do I sign" };
                        var builder = new System.Speech.Recognition.GrammarBuilder();
                        builder.Culture = culture;
                        builder.Append(new System.Speech.Recognition.Choices(phrases));
                        engine.LoadGrammar(new System.Speech.Recognition.Grammar(builder));
                    }
                    engine.LoadGrammar(new System.Speech.Recognition.DictationGrammar());
                    if (args[0] == "--dictate-test")
                    {
                        using (var voice = new SpeechSynthesizer())
                        {
                            voice.SelectVoice(voice.GetInstalledVoices(culture).Last().VoiceInfo.Name);
                            voice.Rate = 0;
                            voice.SetOutputToWaveStream(audio);
                            var sentence = new PromptBuilder(culture);
                            sentence.AppendBreak(TimeSpan.FromMilliseconds(400));
                            sentence.AppendText(culture.Name.StartsWith("de") ? "Wann ist die Rechnung fällig?" : "When is the invoice due?");
                            sentence.AppendBreak(TimeSpan.FromMilliseconds(800));
                            voice.Speak(sentence);
                            voice.SetOutputToNull();
                        }
                        audio.Position = 0;
                        engine.SetInputToWaveStream(audio);
                    }
                    else engine.SetInputToDefaultAudioDevice();
                    var result = engine.Recognize(TimeSpan.FromSeconds(6));
                    Reply(result == null ? "" : result.Text);
                    return 0;
                }
            }
            using (var synth = new SpeechSynthesizer())
            using (var audio = new MemoryStream())
            {
                bool test = args.Length == 1 && args[0] == "--test-output";
                var voices = synth.GetInstalledVoices().Where(v => v.Enabled)
                    .Select(v => new { name = v.VoiceInfo.Name, culture = v.VoiceInfo.Culture.Name }).ToArray();
                if (test) synth.SetOutputToWaveStream(audio);
                object progressLock = new object();
                Prompt currentPrompt = null;
                int position = -1, length = 0, requestId = 0;
                synth.SpeakProgress += (sender, e) => {
                    lock (progressLock) {
                        if (e.Prompt == currentPrompt) { position = e.CharacterPosition; length = e.CharacterCount; }
                    }
                };
                Reply(new { voices, state = synth.State.ToString() });
                string line;
                while ((line = Console.ReadLine()) != null)
                {
                    try
                    {
                        if (line.Length > 700000) throw new ArgumentException();
                        var request = Json.Deserialize<Dictionary<string, object>>(line);
                        string action = (string)request["action"];
                        switch (action)
                        {
                            case "start":
                                string text = (string)request["text"];
                                string voice = (string)request["voice"];
                                int rate = Convert.ToInt32(request["rate"]);
                                if (String.IsNullOrWhiteSpace(text) || text.Length > 100000 || rate < -5 || rate > 5
                                    || !voices.Any(v => v.name == voice)) throw new ArgumentException();
                                if (synth.State == SynthesizerState.Paused) synth.Resume();
                                synth.SpeakAsyncCancelAll();
                                synth.SelectVoice(voice);
                                synth.Rate = rate;
                                lock (progressLock) {
                                    position = -1; length = 0;
                                    requestId = request.ContainsKey("id") ? Convert.ToInt32(request["id"]) : 0;
                                    currentPrompt = new Prompt(text);
                                    synth.SpeakAsync(currentPrompt);
                                }
                                break;
                            case "pause":
                                if (synth.State == SynthesizerState.Speaking) synth.Pause();
                                break;
                            case "resume":
                                if (synth.State == SynthesizerState.Paused) synth.Resume();
                                break;
                            case "stop":
                                if (synth.State == SynthesizerState.Paused) synth.Resume();
                                synth.SpeakAsyncCancelAll();
                                lock (progressLock) { currentPrompt = null; position = -1; length = 0; }
                                break;
                            case "status": case "quit": break;
                            default: throw new ArgumentException();
                        }
                        lock (progressLock) {
                            Reply(new { state = synth.State.ToString(), bytes = test ? audio.Length : 0,
                                        position, length, id = requestId });
                        }
                        if (action == "quit") break;
                    }
                    catch { Reply(new { error = true }); }
                }
                synth.SpeakAsyncCancelAll();
            }
            return 0;
        }
        catch { Reply(new { error = true }); return 1; }
    }
}
