# Guest program (Ruby side). Runs in the sandbox, next to the code it observes.
#
# Usage: harness.rb compile|calls|tests, with the plan in /opt/ct/plan.json.
# Writes one JSON line per event in /out/result, so that a hang loses only what follows it.
# Values are encoded as harness.py encodes the Python ones: the two sides compare as they are.

require "json"
require "stringio"

LIMIT = 10_000
OUT = File.open("/out/result", "a:UTF-8")

def emit(event)
  OUT.write(JSON.generate(event) + "\n")
  OUT.flush
end

def text(value)
  value.to_s.dup.force_encoding(Encoding::UTF_8).scrub("\uFFFD")
end

def hex(value)
  value.negative? ? "-0x#{(-value).to_s(16)}" : "0x#{value.to_s(16)}"
end

# Python's repr of a float that is not integral: the same shortest digits as Float#to_s, written as Python writes them.
def float_repr(value)
  return "nan" if value.nan?
  return value.positive? ? "inf" : "-inf" if value.infinite?
  sign = value.negative? || (value.zero? && 1.0 / value < 0) ? "-" : ""
  return "#{sign}0.0" if value.zero?
  mantissa, exponent = value.abs.to_s.split("e")
  whole, fraction = mantissa.split(".")
  all = whole + fraction
  digits = all.sub(/\A0+/, "")
  point = whole.length + exponent.to_i - (all.length - digits.length) # position of the point after the first significant digit
  digits = digits.sub(/0+\z/, "")
  digits = "0" if digits.empty?
  decimal = point - 1 # exponent of the first digit
  if decimal < -4 || decimal >= 16
    rest = digits[1..]
    "#{sign}#{digits[0]}#{rest.empty? ? "" : ".#{rest}"}e#{decimal.negative? ? "-" : "+"}#{decimal.abs.to_s.rjust(2, "0")}"
  elsif point <= 0
    "#{sign}0.#{"0" * -point}#{digits}"
  elsif point >= digits.length
    "#{sign}#{digits}#{"0" * (point - digits.length)}.0"
  else
    "#{sign}#{digits[0...point]}.#{digits[point..]}"
  end
end

def encode(value, depth = 0)
  case value
  when nil then { "t" => "null" }
  when true, false then { "t" => "bool", "v" => value }
  when Integer then { "t" => "int", "v" => hex(value) }
  when Float
    if value.finite? && value == value.truncate && !(value.zero? && 1.0 / value < 0)
      { "t" => "float", "v" => hex(value.to_i), "integral" => true }
    else
      { "t" => "float", "v" => float_repr(value) }
    end
  else
    # Integer#to_s and Array#join may give US-ASCII: the same text, when it is only ASCII.
    if value.instance_of?(String) && value.length <= LIMIT && value.valid_encoding? &&
       (value.encoding == Encoding::UTF_8 || value.ascii_only?)
      { "t" => "string", "v" => value.encode(Encoding::UTF_8) }
    elsif value.instance_of?(Array) && value.length <= LIMIT && depth < 20
      { "t" => "array", "v" => value.map { |item| encode(item, depth + 1) } }
    elsif value.instance_of?(Hash) && value.length <= LIMIT && depth < 20 && value.keys.all? { |k| k.instance_of?(String) }
      { "t" => "object", "v" => value.to_h { |k, v| [k, encode(v, depth + 1)] } }
    else
      { "t" => "opaque", "v" => value.class.name.to_s }
    end
  end
end

def error(exc)
  { "name" => exc.class.name.to_s, "message" => text(exc.message)[0, LIMIT] }
end

def path_of(relative)
  File.join(Dir.pwd, relative)
end

# Loading a file runs its code once, as Python's import does: what it prints goes to the first case.
def load_file(relative)
  require path_of(relative)
end

def compile_all(plan)
  plan["files"].each do |path|
    event = { "path" => path, "syntax" => nil, "compile" => nil }
    begin
      RubyVM::InstructionSequence.compile_file(path)
    rescue SyntaxError, ScriptError, SystemStackError, NoMemoryError => exc
      line = exc.message[/:(\d+):/, 1] || "?"
      message = text(exc.message).lines.reject { |l| l.strip.empty? }.map { |l| l.sub(/\A.*?:\d+: /, "") }.first.to_s.strip
      event["syntax"] = event["compile"] = "Ligne #{line} : #{message}"
    end
    emit(event)
  end
end

def calls(plan)
  plan["cases"].each do |item|
    emit({ "id" => item["id"], "state" => "start" })
    printed = StringIO.new
    result = {}
    saved = $stdout
    $stdout = printed
    begin
      begin
        load_file(item["module"])
        receiver = TOPLEVEL_BINDING.receiver
        raise NameError, "undefined method '#{item["function"]}'" unless receiver.respond_to?(item["function"], true)
      rescue Exception => exc
        $stdout = saved
        emit({ "id" => item["id"], "state" => "unavailable", "error" => error(exc) })
        next
      end
      args = item["args"]
      begin
        result["value"] = encode(receiver.__send__(item["function"], *args))
      rescue Exception => exc
        result["error"] = error(exc)
      end
    ensure
      $stdout = saved
    end
    emit({ "id" => item["id"], "state" => "done", "stdout" => text(printed.string)[0, LIMIT],
           "args_after" => args.map { |a| encode(a) }, **result })
  end
end

def tests(plan)
  plan["modules"].each do |item|
    key = item["key"]
    begin
      before = Object.private_instance_methods(false)
      load_file(item["module"])
    rescue Exception => exc
      emit({ "id" => key, "state" => "unavailable", "error" => error(exc) })
      next
    end
    receiver = TOPLEVEL_BINDING.receiver
    found = (Object.private_instance_methods(false) - before).select do |name|
      location = receiver.method(name).source_location
      name.to_s.downcase.start_with?("test") && location && File.expand_path(location[0]) == path_of(item["module"])
    end
    found.each do |name|
      test_id = "#{key}::#{name}"
      unless receiver.method(name).parameters.empty?
        emit({ "id" => test_id, "state" => "unsupported", "message" => "Test avec paramètres non pris en charge." })
        next
      end
      emit({ "id" => test_id, "state" => "start" })
      begin
        receiver.__send__(name)
      rescue Exception => exc
        emit({ "id" => test_id, "state" => "failed", "message" => "#{exc.class.name}: #{text(exc.message)}"[0, LIMIT] })
      else
        emit({ "id" => test_id, "state" => "passed", "message" => "" })
      end
    end
  end
end

PLAN = JSON.parse(File.read("/opt/ct/plan.json", encoding: "UTF-8"), allow_nan: true)
{ "compile" => method(:compile_all), "calls" => method(:calls), "tests" => method(:tests) }.fetch(ARGV[0]).call(PLAN)
emit({ "id" => "", "state" => "end" })
