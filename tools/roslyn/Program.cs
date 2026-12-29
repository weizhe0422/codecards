#nullable enable
// Parse text only. No project loading, compilation, user analyzers or execution.
using Microsoft.CodeAnalysis;
using Microsoft.CodeAnalysis.CSharp;
using Microsoft.CodeAnalysis.CSharp.Syntax;
using System.Text.Json;

var tree = CSharpSyntaxTree.ParseText(Console.In.ReadToEnd());
var root = tree.GetRoot();
var rows = new List<object>();
int Line(SyntaxNode n) => tree.GetLineSpan(n.Span).StartLinePosition.Line + 1;
int Last(SyntaxNode n) => tree.GetLineSpan(n.Span).EndLinePosition.Line + 1;
string? Text(ExpressionSyntax? expr) => expr is LiteralExpressionSyntax lit &&
    lit.IsKind(SyntaxKind.StringLiteralExpression) ? lit.Token.ValueText : null;

foreach (var node in root.DescendantNodes()) {
    var name = node switch {
        MethodDeclarationSyntax m => m.Identifier.ValueText,
        ConstructorDeclarationSyntax c => c.Identifier.ValueText,
        LocalFunctionStatementSyntax f => f.Identifier.ValueText,
        PropertyDeclarationSyntax p => p.Identifier.ValueText,
        _ => null
    };
    if (String.IsNullOrWhiteSpace(name)) continue;
    var types = node.Ancestors().OfType<TypeDeclarationSyntax>().Reverse().Select(t => t.Identifier.ValueText);
    var routes = node.ChildNodes().OfType<AttributeListSyntax>().Select(a => a.ToString());
    var sites = new List<object>();
    var calls = new HashSet<string>();
    var errors = new List<int>();
    foreach (var child in node.DescendantNodes(n => n == node || n is not LocalFunctionStatementSyntax)) {
        string? target = null, value = null;
        switch(child) {
            case InvocationExpressionSyntax i:
                target = i.Expression.ToString();
                calls.Add(i.Expression.GetLastToken().ValueText);
                value = Text(i.ArgumentList.Arguments.FirstOrDefault()?.Expression);
                break;
            case AssignmentExpressionSyntax a when a.Left.GetLastToken().ValueText == "CommandText":
                target = "CommandText";
                value = Text(a.Right);
                break;
            case ObjectCreationExpressionSyntax cmd when cmd.Type.GetLastToken().ValueText.EndsWith("Command"):
                target = "CommandText";
                value = Text(cmd.ArgumentList?.Arguments.FirstOrDefault()?.Expression);
                break;
            case ThrowStatementSyntax:
            case ThrowExpressionSyntax:
                errors.Add(Line(child));
                continue;
            default: continue;
        }
        sites.Add(new {target,value,start=Line(child),end=Last(child)});
    }
    rows.Add(new {
        name=string.Join(".",types.Append(name)), start=Line(node), end=Last(node),
        routes=string.Join(" ",routes), calls=calls.Take(500), errors, sites, flow=SqlSyntax.Flow(node)
    });
}
Console.Write(JsonSerializer.Serialize(new {
    format=51, fields=SqlSyntax.Fields(root), rows, diagnostics=tree.GetDiagnostics().Count(d=>d.Severity==DiagnosticSeverity.Error),
    events=root.DescendantNodes().OfType<AssignmentExpressionSyntax>()
        .Where(a=>a.IsKind(SyntaxKind.AddAssignmentExpression))
        .Select(a=>new {line=Line(a), source=a.Left.ToString(), handler=a.Right.DescendantTokens().LastOrDefault(t=>t.IsKind(SyntaxKind.IdentifierToken)).ValueText})
}, new JsonSerializerOptions { MaxDepth=128 }));
