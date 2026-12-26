% Guest program (MATLAB side, run by GNU Octave 9). Runs in the sandbox, next to the code it observes.
%
% Usage: octave-cli --norc harness.m compile|calls|tests, with the plan in /opt/ct/plan.json.
% Writes one JSON line per event in /out/result, so that a hang loses only what follows it.
% The arguments of each call come as MATLAB expressions (m_args, written by the validator from the JSON values);
% values are encoded as harness.py encodes those of a program translated from MATLAB (its MATLAB mode):
% {"t": "mval", "v": {"class", "size", "items" | "text" | "fields"}}, a double written with %.17g as C writes it.
1;

function ct_emit(text)
  fid = fopen('/out/result', 'a');
  fputs(fid, [text "\n"]);
  fclose(fid);
end

function s = ct_string(text)
  % A JSON string: the characters of a char row, \uXXXX for those outside printable ASCII.
  codes = double(text(:)');
  parts = cell(1, numel(codes));
  for k = 1:numel(codes)
    c = codes(k);
    if c == 34
      parts{k} = '\"';
    elseif c == 92
      parts{k} = '\\';
    elseif c < 32 || c > 126
      parts{k} = sprintf('\\u%04x', c);
    else
      parts{k} = char(c);
    end
  end
  s = ['"' [parts{:}] '"'];
end

function s = ct_list(items)
  if isempty(items)
    s = '[]';
  else
    s = ['[' strjoin(items, ',') ']'];
  end
end

function s = ct_double(v)
  if isnan(v)
    s = '"nan"';
  elseif isinf(v)
    if v > 0, s = '"inf"'; else, s = '"-inf"'; end
  elseif v == 0 && 1 / v < 0
    s = '"-0"';
  else
    s = ['"' sprintf('%.17g', v) '"'];
  end
end

function s = ct_text(text)
  if numel(text) > 10000
    text = text(1:10000);
  end
  s = ct_string(text);
end

function s = ct_encode(x, depth)
  % The value as JSON: its class, its size and its items in column-major order.
  if nargin < 2, depth = 0; end
  sz = sprintf('[%d,%d]', size(x, 1), size(x, 2));
  if ndims(x) > 2 || numel(x) > 10000 || depth >= 20
    s = ['{"t":"opaque","v":' ct_string(class(x)) '}'];
  elseif isa(x, 'function_handle')
    s = ['{"t":"mval","v":{"class":"function_handle","text":' ct_string(func2str(x)) '}}'];
  elseif ischar(x)
    codes = double(x(:)');
    if all(codes >= 32 & codes <= 126)
      s = ['{"t":"mval","v":{"class":"char","size":' sz ',"text":' ct_string(x(:)') '}}'];
    else
      s = ['{"t":"mval","v":{"class":"char","size":' sz ',"items":' ct_list(arrayfun(@(c) sprintf('"%d"', c), codes, 'UniformOutput', false)) '}}'];
    end
  elseif islogical(x)
    words = {'false', 'true'};
    s = ['{"t":"mval","v":{"class":"logical","size":' sz ',"items":' ct_list(words(double(x(:)') + 1)) '}}'];
  elseif isa(x, 'double') && isreal(x)
    s = ['{"t":"mval","v":{"class":"double","size":' sz ',"items":' ct_list(arrayfun(@ct_double, x(:)', 'UniformOutput', false)) '}}'];
  elseif iscell(x)
    items = cellfun(@(v) ct_encode(v, depth + 1), x(:)', 'UniformOutput', false);
    s = ['{"t":"mval","v":{"class":"cell","size":' sz ',"items":' ct_list(items) '}}'];
  elseif isstruct(x) && isscalar(x)
    names = fieldnames(x)';
    items = cellfun(@(f) ct_encode(x.(f), depth + 1), names, 'UniformOutput', false);
    s = ['{"t":"mval","v":{"class":"struct","size":' sz ',"fields":' ct_list(cellfun(@ct_string, names, 'UniformOutput', false)) ...
         ',"items":' ct_list(items) '}}'];
  else
    s = ['{"t":"opaque","v":' ct_string(class(x)) '}'];
  end
end

function s = ct_error(err)
  % "Invalid call to f.  Correct usage is: …": the help text of f follows; only the first sentence is a result of the
  % program (the comparison names the rule OCTAVE_USAGE_TEXT when it uses this).
  if strcmp(err.identifier, 'Octave:invalid-fun-call') && ~isempty(strfind(err.message, '.  Correct usage is:'))
    first = err.message(1:strfind(err.message, '.  Correct usage is:')(1) - 1);
    s = ['{"name":"error","message":' ct_text(first) ',"usage":true}'];
  else
    s = ['{"name":"error","message":' ct_text(err.message) '}'];
  end
end

function text = ct_printed(text)
  % print_usage cannot format the help text in the sandbox (no makeinfo): its own two warnings are left out.
  text = regexprep(text, 'warning: print_usage: [^\n]*\n', '');
end

function ct_compile(plan)
  for k = 1:numel(plan.files)
    path = plan.files{k};
    try
      __parse_file__(path);
      ct_emit(['{"path":' ct_string(path) ',"syntax":null,"compile":null}']);
    catch err
      found = regexp(err.message, 'near line (\d+)', 'tokens', 'once');
      lines = strsplit(strtrim(err.message), "\n");
      detail = strtrim(lines{min(3, numel(lines))});
      if isempty(found), at = '?'; else, at = found{1}; end
      text = ct_string(sprintf('Ligne %s : %s', at, detail));
      ct_emit(['{"path":' ct_string(path) ',"syntax":' text ',"compile":' text '}']);
    end
  end
end

function ct_calls(plan)
  cases = plan.cases;
  if isstruct(cases), cases = num2cell(cases); end
  for k = 1:numel(cases)
    item = cases{k};
    id = ct_string(item.id);
    ct_emit(['{"id":' id ',"state":"start"}']);
    name = item.function;
    if exist(name) ~= 2
      ct_emit(['{"id":' id ',"state":"unavailable","error":{"name":"error","message":' ct_string(sprintf("'%s' undefined", name)) '}}']);
      continue
    end
    args = cell(1, numel(item.m_args));
    for a = 1:numel(item.m_args)
      args{a} = eval(item.m_args{a});
    end
    ct_value = [];
    ct_problem = [];
    printed = evalc('try, if item.nargout == 0, feval(name, args{:}); else, ct_value = feval(name, args{:}); end, catch ct_problem, end');
    printed = ct_printed(printed);
    if numel(printed) > 10000, printed = printed(1:10000); end
    after = cellfun(@ct_encode, args, 'UniformOutput', false);
    head = ['{"id":' id ',"state":"done","stdout":' ct_string(printed) ',"args_after":' ct_list(after)];
    if ~isempty(ct_problem)
      ct_emit([head ',"error":' ct_error(ct_problem) '}']);
    elseif item.nargout == 0
      ct_emit([head ',"value":{"t":"null"}}']);
    else
      ct_emit([head ',"value":' ct_encode(ct_value) '}']);
    end
  end
end

function ct_tests(plan)
  % A test is a function file of the project whose name starts with test, run without arguments.
  modules = plan.modules;
  if isstruct(modules), modules = num2cell(modules); end
  for k = 1:numel(modules)
    item = modules{k};
    [~, name] = fileparts(item.module);
    if ~strncmpi(name, 'test', 4) || exist(name) ~= 2
      continue
    end
    id = ct_string([item.key '::' name]);
    ct_emit(['{"id":' id ',"state":"start"}']);
    ct_problem = [];
    evalc('try, feval(name); catch ct_problem, end');
    if isempty(ct_problem)
      ct_emit(['{"id":' id ',"state":"passed","message":""}']);
    else
      ct_emit(['{"id":' id ',"state":"failed","message":' ct_text(['error: ' ct_problem.message]) '}']);
    end
  end
end

warning('off', 'backtrace');  % « warning: … » alone, as the translation writes it (evalc keeps warnings with the output)
ct_args = argv();
ct_plan = jsondecode(fileread('/opt/ct/plan.json'), 'makeValidName', false);
switch ct_args{1}
  case 'compile'
    if ischar(ct_plan.files), ct_plan.files = {ct_plan.files}; end
    if ~iscell(ct_plan.files), ct_plan.files = {}; end
    ct_compile(ct_plan);
  case 'calls'
    ct_calls(ct_plan);
  case 'tests'
    ct_tests(ct_plan);
  otherwise
    fputs(stderr, "mode inconnu\n");
    exit(2);
end
ct_emit('{"id":"","state":"end"}');
