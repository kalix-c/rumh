// إضافة رُمح RUMH لـ VS Code: أوامر تشغيل وبناء وفحص وتنسيق
// وفحص سلامة تستدعي أمر rumh، وأخطاء عربية في لوحة المشكلات.
'use strict';

const { spawn } = require('child_process');
const path = require('path');

// عند الاختبار خارج VS Code لا توجد وحدة vscode؛ بديل صغير يسمح
// بفحص محلّل الأخطاء بـ node وحده دون أن يؤثر في التشغيل الحقيقي.
let vscode;
try {
  vscode = require('vscode');
} catch (_) {
  vscode = {
    DiagnosticSeverity: { Error: 0, Warning: 1, Information: 2 },
    Range: class Range {
      constructor(sl, sc, el, ec) {
        this.start = { line: sl, character: sc };
        this.end = { line: el, character: ec };
      }
    },
    Diagnostic: class Diagnostic {
      constructor(range, message, severity) {
        this.range = range;
        this.message = message;
        this.severity = severity;
      }
    },
  };
}

let output;
let diagnostics;
let terminal;

function executable() {
  const config = vscode.workspace.getConfiguration('rumh');
  return config.get('executablePath') || 'rumh';
}

function activeRumhDocument() {
  const editor = vscode.window.activeTextEditor;
  if (!editor || editor.document.languageId !== 'rumh') {
    vscode.window.showErrorMessage(
      'رُمح: افتح ملفاً بامتداد .rumh أولاً.');
    return null;
  }
  return editor.document;
}

async function savedDocument() {
  const document = activeRumhDocument();
  if (!document) return null;
  if (document.isUntitled) {
    vscode.window.showErrorMessage(
      'رُمح: احفظ الملف بامتداد .rumh أولاً.');
    return null;
  }
  if (document.isDirty) await document.save();
  return document;
}

// تحويل مخرجات rumh check إلى تشخيصات لوحة المشكلات.
// يقبل الصور الشائعة: «السطر 3: ...» و«سطر 3، عمود 5: ...»
// و«file.rumh:3:5: ...» و«3:5 ...». الرسالة تبقى عربية كما خرجت.
function parseDiagnostics(text, exitCode) {
  const found = [];
  const lines = String(text || '').split(/\r?\n/);
  for (const raw of lines) {
    const line = raw.trim();
    if (!line) continue;
    let match = line.match(/(?:السطر|سطر)\s*(\d+)(?:\s*[،,]?\s*(?:العمود|عمود)\s*(\d+))?/);
    if (!match) match = line.match(/\.rumh:(\d+)(?::(\d+))?/);
    if (!match) match = line.match(/^(\d+):(\d+)\b/);
    if (!match) continue;
    const lineNo = Math.max(0, parseInt(match[1], 10) - 1);
    const colNo = match[2] ? Math.max(0, parseInt(match[2], 10) - 1) : 0;
    const severity = /تحذير|تنبيه/.test(line)
      ? vscode.DiagnosticSeverity.Warning
      : vscode.DiagnosticSeverity.Error;
    const diagnostic = new vscode.Diagnostic(
      new vscode.Range(lineNo, colNo, lineNo, colNo + 1),
      line, severity);
    diagnostic.source = 'رُمح';
    found.push(diagnostic);
  }
  if (!found.length && exitCode !== 0) {
    const first = lines.map((l) => l.trim()).find(Boolean);
    if (first) {
      const diagnostic = new vscode.Diagnostic(
        new vscode.Range(0, 0, 0, 1), first,
        vscode.DiagnosticSeverity.Error);
      diagnostic.source = 'رُمح';
      found.push(diagnostic);
    }
  }
  return found;
}

function runRumh(args, cwd) {
  return new Promise((resolve) => {
    const exe = executable();
    const child = spawn(exe, args, { cwd });
    let stdout = '';
    let stderr = '';
    child.stdout.on('data', (d) => { stdout += d; });
    child.stderr.on('data', (d) => { stderr += d; });
    child.on('error', (error) => {
      resolve({ code: -1, stdout, stderr, error, exe });
    });
    child.on('close', (code) => {
      resolve({ code: code === null ? -1 : code, stdout, stderr, exe });
    });
  });
}

function reportMissingExe(result) {
  if (result.error && result.error.code === 'ENOENT') {
    vscode.window.showErrorMessage(
      `رُمح: لم أجد الأمر «${result.exe}». ثبّت رُمح أولاً، ` +
      'أو اضبط مساره في إعداد rumh.executablePath.');
    return true;
  }
  return false;
}

function showResult(title, result) {
  output.appendLine(`\n— ${title} —`);
  if (result.stdout) output.append(result.stdout);
  if (result.stderr) output.append(result.stderr);
  output.show(true);
}

async function checkDocument(document, quietWhenClean) {
  const file = document.uri.fsPath;
  const result = await runRumh(['check', file], path.dirname(file));
  if (reportMissingExe(result)) return result;
  const found = parseDiagnostics(
    `${result.stdout}\n${result.stderr}`, result.code);
  diagnostics.set(document.uri, found);
  if (found.length) {
    showResult('فحص رُمح', result);
    // rumh check يخرج بـ1 للتحذيرات وحدها وبـ2 لأخطاء الصياغة
    const onlyWarnings = found.every(
      (d) => d.severity === vscode.DiagnosticSeverity.Warning);
    const message =
      `رُمح: وُجدت ${found.length} مشكلة. انظر لوحة المشكلات.`;
    if (onlyWarnings) vscode.window.showWarningMessage(message);
    else vscode.window.showErrorMessage(message);
  } else if (!quietWhenClean) {
    showResult('فحص رُمح', result);
    vscode.window.showInformationMessage('رُمح: الفحص سليم، لا أخطاء.');
  }
  return result;
}

function shellQuote(value) {
  return `'${String(value).replace(/'/g, `'\\''`)}'`;
}

async function commandRun() {
  const document = await savedDocument();
  if (!document) return;
  const file = document.uri.fsPath;
  // التشغيل في الطرفية حتى تعمل البرامج التي تسأل المستخدم.
  if (!terminal || terminal.exitStatus !== undefined) {
    terminal = vscode.window.createTerminal({
      name: 'رُمح', cwd: path.dirname(file),
    });
  }
  terminal.show();
  terminal.sendText(
    `${shellQuote(executable())} run ${shellQuote(file)}`);
}

async function commandBuild() {
  const document = await savedDocument();
  if (!document) return;
  const file = document.uri.fsPath;
  const result = await runRumh(['build', file], path.dirname(file));
  if (reportMissingExe(result)) return;
  diagnostics.set(document.uri, parseDiagnostics(
    `${result.stdout}\n${result.stderr}`, result.code));
  showResult('بناء رُمح', result);
  if (result.code === 0) {
    vscode.window.showInformationMessage('رُمح: تم البناء بنجاح.');
  } else {
    vscode.window.showErrorMessage(
      'رُمح: فشل البناء. انظر المخرجات ولوحة المشكلات.');
  }
}

async function commandCheck() {
  const document = await savedDocument();
  if (document) await checkDocument(document, false);
}

async function formatDocument(document) {
  const file = document.uri.fsPath;
  const result = await runRumh(
    ['format', file, '--stdout'], path.dirname(file));
  if (reportMissingExe(result)) return null;
  if (result.code !== 0 || !result.stdout) {
    diagnostics.set(document.uri, parseDiagnostics(
      `${result.stdout}\n${result.stderr}`, result.code));
    showResult('تنسيق رُمح', result);
    vscode.window.showErrorMessage('رُمح: فشل التنسيق.');
    return null;
  }
  const full = new vscode.Range(
    document.positionAt(0),
    document.positionAt(document.getText().length));
  return [vscode.TextEdit.replace(full, result.stdout)];
}

async function commandFormat() {
  const document = await savedDocument();
  if (!document) return;
  const edits = await formatDocument(document);
  if (!edits) return;
  const edit = new vscode.WorkspaceEdit();
  edit.set(document.uri, edits);
  await vscode.workspace.applyEdit(edit);
  vscode.window.showInformationMessage('رُمح: تم التنسيق.');
}

async function commandDoctor() {
  const result = await runRumh(['doctor'], undefined);
  if (reportMissingExe(result)) return;
  showResult('فحص سلامة رُمح (doctor)', result);
  if (result.code === 0) {
    vscode.window.showInformationMessage('رُمح: فحص السلامة سليم.');
  } else {
    vscode.window.showWarningMessage(
      'رُمح: فحص السلامة وجد نقصاً. انظر المخرجات.');
  }
}

function activate(context) {
  output = vscode.window.createOutputChannel('رُمح RUMH');
  diagnostics = vscode.languages.createDiagnosticCollection('rumh');
  context.subscriptions.push(
    output,
    diagnostics,
    vscode.commands.registerCommand('rumh.run', commandRun),
    vscode.commands.registerCommand('rumh.build', commandBuild),
    vscode.commands.registerCommand('rumh.check', commandCheck),
    vscode.commands.registerCommand('rumh.format', commandFormat),
    vscode.commands.registerCommand('rumh.doctor', commandDoctor),
    vscode.languages.registerDocumentFormattingEditProvider(
      { language: 'rumh', scheme: 'file' },
      { provideDocumentFormattingEdits: (doc) => formatDocument(doc) }),
    vscode.workspace.onDidSaveTextDocument((document) => {
      const config = vscode.workspace.getConfiguration('rumh');
      if (document.languageId === 'rumh' &&
          config.get('checkOnSave')) {
        checkDocument(document, true);
      }
    }),
    vscode.window.onDidCloseTerminal((closed) => {
      if (closed === terminal) terminal = undefined;
    }),
  );
}

function deactivate() {}

module.exports = { activate, deactivate, _parseDiagnostics: parseDiagnostics };
