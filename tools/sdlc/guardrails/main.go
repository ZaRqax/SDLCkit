package main

import (
	"encoding/json"
	"fmt"
	"go/ast"
	"go/importer"
	"go/parser"
	"go/token"
	"go/types"
	"io"
	"os"
	"os/exec"
	"path"
	"path/filepath"
	"slices"
	"strings"
)

type goPackage struct {
	Dir, ImportPath, Export string
	GoFiles                 []string
	ImportMap               map[string]string
	DepOnly                 bool
	Module                  *struct {
		Main bool
		Path string
	}
}

type module struct {
	Path, Domain, Repository, Transport string
	CompositionRoots, OptionalPackages  []string
}

func under(name, prefix string) bool {
	return name == prefix || strings.HasPrefix(name, prefix+"/")
}

func packagePath(name string) string {
	// go list appends the tested variant in brackets to its synthetic identities.
	name, _, _ = strings.Cut(name, " [")
	return name
}

func namePackage(typ types.Type) string {
	typ = types.Unalias(typ)
	if pointer, ok := typ.(*types.Pointer); ok {
		typ = types.Unalias(pointer.Elem())
	}
	if named, ok := typ.(*types.Named); ok && named.Obj().Pkg() != nil {
		return packagePath(named.Obj().Pkg().Path())
	}
	return ""
}

func optional(typ types.Type, optionalPackages []string) bool {
	named, ok := types.Unalias(typ).(*types.Named)
	return ok && named.Obj().Name() == "T" && named.Obj().Pkg() != nil &&
		slices.Contains(optionalPackages, packagePath(named.Obj().Pkg().Path())) && named.TypeArgs().Len() == 1
}

func missingFields(literal *ast.CompositeLit, info *types.Info, optionalPackages []string) []string {
	structure, ok := info.TypeOf(literal).Underlying().(*types.Struct)
	if !ok {
		return nil
	}
	present := make(map[string]bool)
	for i, element := range literal.Elts {
		if pair, ok := element.(*ast.KeyValueExpr); ok {
			if name, ok := pair.Key.(*ast.Ident); ok {
				present[name.Name] = true
			}
		} else if i < structure.NumFields() {
			present[structure.Field(i).Name()] = true
		}
	}
	var missing []string
	for i := 0; i < structure.NumFields(); i++ {
		field := structure.Field(i)
		if field.Name() != "_" && !present[field.Name()] && !optional(field.Type(), optionalPackages) {
			missing = append(missing, field.Name())
		}
	}
	return missing
}

func repositorySelection(selector *types.Selection, repository string) bool {
	if selector == nil {
		return false
	}
	if under(namePackage(selector.Recv()), repository) {
		return true
	}
	switch value := selector.Obj().(type) {
	case *types.Func:
		signature := value.Type().(*types.Signature)
		return signature.Recv() != nil && under(namePackage(signature.Recv().Type()), repository)
	case *types.Var:
		// Access to a repository-valued field on an otherwise permitted object.
		return under(namePackage(value.Type()), repository)
	default:
		return false
	}
}

func inspect(file *ast.File, info *types.Info, domain, repository string, transport bool, optionalPackages []string, report func(token.Pos, string)) {
	ast.Inspect(file, func(node ast.Node) bool {
		switch expression := node.(type) {
		case *ast.CompositeLit:
			if under(namePackage(info.TypeOf(expression)), domain) {
				if fields := missingFields(expression, info, optionalPackages); len(fields) > 0 {
					report(expression.Pos(), "DOM001 fill every required domain field or declare an optional.T field; missing "+strings.Join(fields, ", "))
				}
			}
		case *ast.ImportSpec:
			if transport {
				name := info.Implicits[expression]
				if expression.Name != nil {
					name = info.Defs[expression.Name]
				}
				if pkg, ok := name.(*types.PkgName); ok && under(packagePath(pkg.Imported().Path()), repository) {
					report(expression.Pos(), "ARCH001 transport must depend on a service; remove the direct repository import")
				}
			}
		case *ast.SelectorExpr:
			if transport && repositorySelection(info.Selections[expression], repository) {
				report(expression.Pos(), "ARCH001 transport must call a service; move repository access into the service")
			}
		}
		return true
	})
}

func listPackages(directory string) ([]goPackage, error) {
	moduleFlag := "-mod=readonly"
	if _, err := os.Stat(filepath.Join(directory, "vendor", "modules.txt")); err == nil {
		moduleFlag = "-mod=vendor"
	}
	command := exec.Command("go", "list", moduleFlag, "-deps", "-test", "-export", "-json", "./...")
	command.Dir = directory
	output, err := command.Output()
	if err != nil {
		if failure, ok := err.(*exec.ExitError); ok {
			return nil, fmt.Errorf("go list: %s", strings.TrimSpace(string(failure.Stderr)))
		}
		return nil, err
	}
	decoder := json.NewDecoder(strings.NewReader(string(output)))
	var packages []goPackage
	for decoder.More() {
		var pkg goPackage
		if err := decoder.Decode(&pkg); err != nil {
			return nil, err
		}
		packages = append(packages, pkg)
	}
	return packages, nil
}

func inspectModule(root string, config module, diagnostics map[string]bool) error {
	packages, err := listPackages(filepath.Join(root, config.Path))
	if err != nil {
		return err
	}
	exports := make(map[string]string)
	for _, pkg := range packages {
		if pkg.Export != "" {
			exports[pkg.ImportPath] = pkg.Export
		}
	}
	for _, pkg := range packages {
		if pkg.DepOnly || pkg.Module == nil || !pkg.Module.Main || strings.HasSuffix(pkg.ImportPath, ".test") {
			continue
		}
		fileset := token.NewFileSet()
		var files []*ast.File
		for _, name := range pkg.GoFiles {
			filename := filepath.Join(pkg.Dir, name)
			file, err := parser.ParseFile(fileset, filename, nil, 0)
			if err != nil {
				return err
			}
			files = append(files, file)
		}
		conf := types.Config{
			Importer: importer.ForCompiler(fileset, "gc", func(importPath string) (io.ReadCloser, error) {
				if mapped := pkg.ImportMap[importPath]; mapped != "" {
					importPath = mapped
				}
				return os.Open(exports[importPath])
			}),
		}
		info := &types.Info{
			Types:      make(map[ast.Expr]types.TypeAndValue),
			Selections: make(map[*ast.SelectorExpr]*types.Selection),
			Defs:       make(map[*ast.Ident]types.Object),
			Implicits:  make(map[ast.Node]types.Object),
		}
		if _, err := conf.Check(pkg.ImportPath, fileset, files, info); err != nil {
			return err
		}
		for _, file := range files {
			filename := fileset.Position(file.Pos()).Filename
			moduleRelative, err := filepath.Rel(filepath.Join(root, config.Path), filename)
			if err != nil {
				return err
			}
			relativeDir := path.Dir(filepath.ToSlash(moduleRelative))
			transport := under(relativeDir, config.Transport) && !slices.Contains(config.CompositionRoots, filepath.ToSlash(moduleRelative))

			inspect(file, info, path.Join(pkg.Module.Path, config.Domain), path.Join(pkg.Module.Path, config.Repository), transport,
				append([]string{path.Join(pkg.Module.Path, "optional")}, config.OptionalPackages...),
				func(position token.Pos, message string) {
					location := fileset.Position(position)
					relative, err := filepath.Rel(root, location.Filename)
					if err == nil {
						diagnostics[fmt.Sprintf("%s:%d:%d: %s", filepath.ToSlash(relative), location.Line, location.Column, message)] = true
					}
				})
		}
	}
	return nil
}

func main() {
	if len(os.Args) != 3 {
		fmt.Fprintln(os.Stderr, "usage: guardrails ROOT MODULES_JSON")
		os.Exit(2)
	}
	var modules []module
	if err := json.Unmarshal([]byte(os.Args[2]), &modules); err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(2)
	}
	diagnostics := make(map[string]bool)
	for _, config := range modules {
		if err := inspectModule(os.Args[1], config, diagnostics); err != nil {
			fmt.Fprintf(os.Stderr, "GO000 %s: %v\n", config.Path, err)
			os.Exit(2)
		}
	}
	all := make([]string, 0, len(diagnostics))
	for diagnostic := range diagnostics {
		all = append(all, diagnostic)
	}
	slices.Sort(all)
	for _, diagnostic := range all {
		fmt.Fprintln(os.Stderr, diagnostic)
	}
	if len(all) > 0 {
		os.Exit(1)
	}
}
