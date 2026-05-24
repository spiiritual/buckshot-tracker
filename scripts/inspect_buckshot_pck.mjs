import fs from "node:fs/promises";
import path from "node:path";

const MAGIC = Buffer.from("GDPC", "ascii");
const PACK_VERSION_MIN = 2;
const PACK_VERSION_MAX = 4;
const MAX_REASONABLE_FILE_COUNT = 250000;
const MAX_REASONABLE_PATH_LENGTH = 16 * 1024;
const PACK_REL_FILEBASE = 1 << 1;

function usage() {
  console.error(
    [
      "Usage:",
      "  node scripts/inspect_buckshot_pck.mjs summary <exe>",
      "  node scripts/inspect_buckshot_pck.mjs list <exe> [pattern]",
      "  node scripts/inspect_buckshot_pck.mjs extract <exe> <outDir> [pattern]",
      "",
      "Examples:",
      '  node scripts/inspect_buckshot_pck.mjs summary "C:\\path\\Buckshot Roulette.exe"',
      '  node scripts/inspect_buckshot_pck.mjs list "C:\\path\\Buckshot Roulette.exe" shell',
      '  node scripts/inspect_buckshot_pck.mjs extract "C:\\path\\Buckshot Roulette.exe" extracted shell.scn',
    ].join("\n"),
  );
}

function toBigInt(value) {
  return typeof value === "bigint" ? value : BigInt(value);
}

async function readSlice(file, start, length) {
  const buffer = Buffer.alloc(length);
  const { bytesRead } = await file.read(buffer, 0, length, start);
  return buffer.subarray(0, bytesRead);
}

async function readU32LE(file, offset) {
  const buffer = await readSlice(file, offset, 4);
  if (buffer.length !== 4) {
    throw new Error(`Unexpected EOF reading u32 at ${offset}`);
  }
  return buffer.readUInt32LE(0);
}

async function readU64LE(file, offset) {
  const buffer = await readSlice(file, offset, 8);
  if (buffer.length !== 8) {
    throw new Error(`Unexpected EOF reading u64 at ${offset}`);
  }
  return buffer.readBigUInt64LE(0);
}

async function findHeader(file, fileSize) {
  const chunkSize = 8 * 1024 * 1024;
  let offset = 0;
  let carry = Buffer.alloc(0);

  while (offset < fileSize) {
    const length = Math.min(chunkSize, fileSize - offset);
    const chunk = await readSlice(file, offset, length);
    const haystack = carry.length ? Buffer.concat([carry, chunk]) : chunk;

    let searchFrom = 0;
    for (;;) {
      const found = haystack.indexOf(MAGIC, searchFrom);
      if (found === -1) {
        break;
      }

      const absolute = offset - carry.length + found;
      const parsed = await tryParseHeaderAt(file, absolute, fileSize);
      if (parsed) {
        return parsed;
      }

      searchFrom = found + 1;
    }

    carry = haystack.subarray(Math.max(0, haystack.length - (MAGIC.length - 1)));
    offset += chunk.length;
  }

  return null;
}

async function tryParseHeaderAt(file, headerOffset, fileSize) {
  if (headerOffset < 0 || headerOffset + 40 >= fileSize) {
    return null;
  }

  try {
    const version = await readU32LE(file, headerOffset + 4);
    if (version < PACK_VERSION_MIN || version > PACK_VERSION_MAX) {
      return null;
    }

    const verMajor = await readU32LE(file, headerOffset + 8);
    const verMinor = await readU32LE(file, headerOffset + 12);
    const verPatch = await readU32LE(file, headerOffset + 16);
    const packFlags = await readU32LE(file, headerOffset + 20);
    const relativeFileBase = await readU64LE(file, headerOffset + 24);
    const shouldUseRelativeBase = version >= 3 || (version === 2 && (packFlags & PACK_REL_FILEBASE) !== 0);
    const fileBase = shouldUseRelativeBase ? relativeFileBase + BigInt(headerOffset) : relativeFileBase;

    let directoryOffset;
    if (version >= 3) {
      const relativeDirectoryOffset = await readU64LE(file, headerOffset + 32);
      directoryOffset = Number(relativeDirectoryOffset + BigInt(headerOffset));
    } else {
      directoryOffset = headerOffset + 96;
    }

    if (directoryOffset < 0 || directoryOffset + 4 > fileSize) {
      return null;
    }

    const fileCount = await readU32LE(file, directoryOffset);
    if (fileCount <= 0 || fileCount > MAX_REASONABLE_FILE_COUNT) {
      return null;
    }

    const firstEntryOffset = directoryOffset + 4;
    const firstPath = await validateEntriesNearHeader(file, fileSize, firstEntryOffset, fileCount, fileBase);
    if (!firstPath) {
      return null;
    }

    return {
      headerOffset,
      version,
      engineVersion: `${verMajor}.${verMinor}.${verPatch}`,
      packFlags,
      fileBase,
      directoryOffset,
      fileCount,
      firstPath,
    };
  } catch {
    return null;
  }
}

async function validateEntriesNearHeader(file, fileSize, cursorStart, fileCount, fileBase) {
  let cursor = cursorStart;
  const samples = Math.min(fileCount, 5);
  let firstPath = null;

  for (let i = 0; i < samples; i += 1) {
    if (cursor + 4 > fileSize) {
      return null;
    }

    const pathLength = await readU32LE(file, cursor);
    cursor += 4;
    if (pathLength <= 0 || pathLength > MAX_REASONABLE_PATH_LENGTH || cursor + pathLength + 36 > fileSize) {
      return null;
    }

    const pathBytes = await readSlice(file, cursor, pathLength);
    const resourcePath = pathBytes.toString("utf8").replace(/\0+$/, "");
    cursor += pathLength;

    if (!resourcePath.startsWith("res://") && !resourcePath.startsWith(".godot/")) {
      return null;
    }

    const relativeOffset = await readU64LE(file, cursor);
    cursor += 8;
    const size = await readU64LE(file, cursor);
    cursor += 8;

    cursor += 16; // md5
    cursor += 4; // flags

    const absoluteOffset = fileBase + relativeOffset;
    if (absoluteOffset < 0 || absoluteOffset > toBigInt(fileSize) || absoluteOffset + size > toBigInt(fileSize)) {
      return null;
    }

    if (!firstPath) {
      firstPath = resourcePath;
    }
  }

  return firstPath;
}

async function parseEntries(file, header, fileSize) {
  const entries = [];
  let cursor = header.directoryOffset + 4;

  for (let i = 0; i < header.fileCount; i += 1) {
    const pathLength = await readU32LE(file, cursor);
    cursor += 4;

    const pathBytes = await readSlice(file, cursor, pathLength);
    if (pathBytes.length !== pathLength) {
      throw new Error(`Unexpected EOF reading path for entry ${i}`);
    }
    const resourcePath = pathBytes.toString("utf8").replace(/\0+$/, "");
    cursor += pathLength;

    const relativeOffset = await readU64LE(file, cursor);
    cursor += 8;
    const size = await readU64LE(file, cursor);
    cursor += 8;

    const md5 = await readSlice(file, cursor, 16);
    cursor += 16;

    const flags = await readU32LE(file, cursor);
    cursor += 4;

    const absoluteOffset = header.fileBase + relativeOffset;
    if (absoluteOffset < 0 || absoluteOffset > toBigInt(fileSize)) {
      throw new Error(`Entry points outside file: ${resourcePath}`);
    }

    entries.push({
      resourcePath,
      relativeOffset,
      absoluteOffset,
      size,
      flags,
      md5: md5.toString("hex"),
    });
  }

  return entries;
}

function filterEntries(entries, pattern) {
  if (!pattern) {
    return entries;
  }

  const lower = pattern.toLowerCase();
  return entries.filter((entry) => entry.resourcePath.toLowerCase().includes(lower));
}

async function extractEntries(file, entries, outDir) {
  for (const entry of entries) {
    const relativePath = entry.resourcePath.replace(/^res:\/\//, "");
    const destination = path.join(outDir, relativePath);
    await fs.mkdir(path.dirname(destination), { recursive: true });

    const size = Number(entry.size);
    if (!Number.isSafeInteger(size)) {
      throw new Error(`Entry too large to extract safely in one chunk: ${entry.resourcePath}`);
    }

    const content = await readSlice(file, Number(entry.absoluteOffset), size);
    await fs.writeFile(destination, content);
    console.log(`${entry.resourcePath} -> ${destination}`);
  }
}

function printSummary(header, entries) {
  const extensions = new Map();
  for (const entry of entries) {
    const ext = path.extname(entry.resourcePath).toLowerCase() || "<none>";
    extensions.set(ext, (extensions.get(ext) ?? 0) + 1);
  }

  const topExtensions = [...extensions.entries()]
    .sort((a, b) => b[1] - a[1])
    .slice(0, 15);

  console.log(`header_offset=${header.headerOffset}`);
  console.log(`pack_version=${header.version}`);
  console.log(`engine_version=${header.engineVersion}`);
  console.log(`pack_flags=${header.packFlags}`);
  console.log(`directory_offset=${header.directoryOffset}`);
  console.log(`file_base=${header.fileBase.toString()}`);
  console.log(`file_count=${header.fileCount}`);
  console.log(`first_path=${header.firstPath}`);
  console.log("top_extensions=");
  for (const [ext, count] of topExtensions) {
    console.log(`  ${ext} ${count}`);
  }
}

async function main() {
  const [, , command, exePath, arg3, arg4] = process.argv;
  if (!command || !exePath) {
    usage();
    process.exitCode = 1;
    return;
  }

  const file = await fs.open(exePath, "r");
  try {
    const { size: fileSize } = await file.stat();
    const header = await findHeader(file, fileSize);
    if (!header) {
      throw new Error("No valid embedded Godot pack header found.");
    }

    const entries = await parseEntries(file, header, fileSize);

    if (command === "summary") {
      printSummary(header, entries);
      return;
    }

    if (command === "list") {
      const matches = filterEntries(entries, arg3);
      for (const entry of matches) {
        console.log(
          `${entry.resourcePath}\t${entry.size.toString()}\t${entry.absoluteOffset.toString()}\tflags=${entry.flags}`,
        );
      }
      return;
    }

    if (command === "extract") {
      if (!arg3) {
        throw new Error("extract requires an output directory.");
      }
      const outDir = path.resolve(arg3);
      const matches = filterEntries(entries, arg4);
      if (matches.length === 0) {
        throw new Error(`No entries matched pattern: ${arg4 ?? "<all>"}`);
      }
      await extractEntries(file, matches, outDir);
      return;
    }

    throw new Error(`Unknown command: ${command}`);
  } finally {
    await file.close();
  }
}

main().catch((error) => {
  console.error(error.message);
  process.exitCode = 1;
});
