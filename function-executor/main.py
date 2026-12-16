"""
Function Executor Service (M7)
Provides HTTP API for executing OS commands via the OS Executor binary
"""

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import List, Optional, Dict, Any
import asyncio
import os
import json
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = FastAPI(
    title="Function Executor",
    description="Execute OS commands, browser automation, and other functions securely",
    version="1.0.0",
)

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# Request/Response models
class OSCommandRequest(BaseModel):
    command: str
    args: List[str] = []
    working_dir: Optional[str] = None


class OSCommandResponse(BaseModel):
    success: bool
    stdout: Optional[str] = None
    stderr: Optional[str] = None
    exit_code: int
    command: str
    args: List[str]
    error: Optional[str] = None


class FileListRequest(BaseModel):
    path: str = "."
    include_hidden: bool = False
    long_format: bool = True


class FileReadRequest(BaseModel):
    path: str
    max_lines: Optional[int] = None


class SafePathsResponse(BaseModel):
    paths: List[str]
    description: str


# OS Executor binary path (adjust based on deployment)
OS_EXECUTOR_BINARY = os.getenv("OS_EXECUTOR_BINARY", "/usr/local/bin/os-executor")


async def execute_os_command(
    command: str, args: List[str], working_dir: Optional[str] = None
) -> OSCommandResponse:
    """
    Execute a command via the OS Executor binary.

    The OS Executor provides whitelisting, sandboxing, and security features.
    """
    try:
        # Build command: os-executor exec <command> [args...]
        cmd = [OS_EXECUTOR_BINARY, "exec", command] + args

        logger.info(f"Executing: {' '.join(cmd)}")

        # Execute with subprocess
        process = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=working_dir,
        )

        # Wait for completion with timeout
        stdout, stderr = await asyncio.wait_for(
            process.communicate(),
            timeout=30.0,  # 30 second timeout
        )

        return OSCommandResponse(
            success=process.returncode == 0,
            stdout=stdout.decode("utf-8", errors="replace") if stdout else None,
            stderr=stderr.decode("utf-8", errors="replace") if stderr else None,
            exit_code=process.returncode or 0,
            command=command,
            args=args,
        )

    except asyncio.TimeoutError:
        logger.error(f"Command timed out: {command} {args}")
        return OSCommandResponse(
            success=False,
            stdout=None,
            stderr=None,
            exit_code=-1,
            command=command,
            args=args,
            error="Command execution timed out after 30 seconds",
        )
    except FileNotFoundError:
        logger.error(f"OS Executor binary not found at: {OS_EXECUTOR_BINARY}")
        return OSCommandResponse(
            success=False,
            stdout=None,
            stderr=None,
            exit_code=-1,
            command=command,
            args=args,
            error=f"OS Executor binary not found at {OS_EXECUTOR_BINARY}",
        )
    except Exception as e:
        logger.error(f"Command execution failed: {e}")
        return OSCommandResponse(
            success=False,
            stdout=None,
            stderr=None,
            exit_code=-1,
            command=command,
            args=args,
            error=str(e),
        )


# Health check
@app.get("/health")
async def health():
    """Health check endpoint"""
    return {
        "status": "healthy",
        "service": "function-executor",
        "version": "1.0.0",
        "os_executor_binary": OS_EXECUTOR_BINARY,
        "os_executor_exists": os.path.exists(OS_EXECUTOR_BINARY),
    }


@app.get("/")
async def root():
    """Root endpoint"""
    return {
        "message": "Function Executor Service",
        "version": "1.0.0",
        "endpoints": [
            "/health",
            "/execute/os-command",
            "/execute/file-list",
            "/execute/file-read",
            "/execute/safe-paths",
            "/docs",
        ],
    }


# OS Command Execution
@app.post("/execute/os-command", response_model=OSCommandResponse)
async def execute_command_endpoint(request: OSCommandRequest):
    """
    Execute a whitelisted OS command via the OS Executor.

    Examples:
    - {"command": "ls", "args": ["-la", "/home"]}
    - {"command": "cat", "args": ["/etc/hosts"]}
    - {"command": "echo", "args": ["Hello World"]}
    """
    return await execute_os_command(request.command, request.args, request.working_dir)


# File Operations
@app.post("/execute/file-list")
async def file_list(request: FileListRequest):
    """
    List files in a directory (safe equivalent of `ls`).

    Args:
        path: Directory path to list
        include_hidden: Include hidden files (files starting with .)
        long_format: Use long format with details

    Returns:
        File listing with details
    """
    args = []

    if request.long_format:
        args.append("-l")

    if request.include_hidden:
        args.append("-a")

    args.append(request.path)

    result = await execute_os_command("ls", args)

    if result.success:
        return {
            "success": True,
            "path": request.path,
            "files": result.stdout,
            "command": f"ls {' '.join(args)}",
        }
    else:
        raise HTTPException(
            status_code=400,
            detail={
                "error": "Failed to list files",
                "stderr": result.stderr,
                "exit_code": result.exit_code,
            },
        )


@app.post("/execute/file-read")
async def file_read(request: FileReadRequest):
    """
    Read file contents (safe equivalent of `cat`).

    Args:
        path: File path to read
        max_lines: Limit number of lines returned

    Returns:
        File contents
    """
    args = [request.path]

    result = await execute_os_command("cat", args)

    if result.success:
        content = result.stdout or ""

        # Limit lines if requested
        if request.max_lines:
            lines = content.split("\n")
            content = "\n".join(lines[: request.max_lines])

            if len(lines) > request.max_lines:
                content += f"\n... ({len(lines) - request.max_lines} more lines)"

        return {
            "success": True,
            "path": request.path,
            "content": content,
            "lines": len((result.stdout or "").split("\n")),
            "size_bytes": len(result.stdout or ""),
        }
    else:
        raise HTTPException(
            status_code=400,
            detail={
                "error": "Failed to read file",
                "path": request.path,
                "stderr": result.stderr,
                "exit_code": result.exit_code,
            },
        )


@app.get("/execute/safe-paths", response_model=SafePathsResponse)
async def get_safe_paths():
    """
    Get list of safe paths that can be accessed.

    These paths are whitelisted by the OS Executor for security.
    """
    # Common safe paths (OS Executor whitelist)
    safe_paths = [
        "/home",
        "/tmp",
        "/var/tmp",
        "/etc/hosts",
        "/etc/hostname",
        "/proc/cpuinfo",
        "/proc/meminfo",
        "$HOME",
        ".",
    ]

    return SafePathsResponse(
        paths=safe_paths, description="Whitelisted paths accessible via OS Executor"
    )


# List whitelisted commands
@app.get("/execute/whitelisted-commands")
async def get_whitelisted_commands():
    """
    Get list of whitelisted commands from OS Executor.
    """
    try:
        process = await asyncio.create_subprocess_exec(
            OS_EXECUTOR_BINARY,
            "list",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )

        stdout, stderr = await process.communicate()

        if process.returncode == 0:
            return {"success": True, "output": stdout.decode("utf-8", errors="replace")}
        else:
            return {"success": False, "error": stderr.decode("utf-8", errors="replace")}
    except Exception as e:
        return {"success": False, "error": str(e)}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8007)
