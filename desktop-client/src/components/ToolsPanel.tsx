import React, { useState, useMemo } from 'react';
import { motion, AnimatePresence } from 'framer-motion';
import { useAppStore } from '@store/appStore';

interface ToolExecution {
  id: string;
  tool: string;
  status: 'running' | 'complete' | 'error';
  result?: string;
  parameters?: Record<string, any>;
  timestamp: Date;
  duration?: number;
}

interface ToolsPanelProps {
  onRetryTool?: (execution: ToolExecution) => void;
  onClearHistory?: () => void;
}

type FilterType = 'all' | 'running' | 'complete' | 'error';

export const ToolsPanel: React.FC<ToolsPanelProps> = ({
  onRetryTool,
  onClearHistory,
}) => {
  const messages = useAppStore((state) => state.messages);
  const [filter, setFilter] = useState<FilterType>('all');
  const [expandedId, setExpandedId] = useState<string | null>(null);

  // Extract tool executions from messages
  const toolExecutions: ToolExecution[] = useMemo(() => {
    return messages
      .filter((m) => m.toolStatus)
      .map((m) => ({
        id: m.id,
        tool: m.toolStatus!.tool,
        status: m.toolStatus!.status,
        result: m.toolStatus!.result,
        parameters: undefined, // Would need to store this in messages
        timestamp: m.timestamp,
        duration: undefined, // Would need to calculate this
      }));
  }, [messages]);

  // Filter executions
  const filteredExecutions = useMemo(() => {
    if (filter === 'all') return toolExecutions;
    return toolExecutions.filter((e) => e.status === filter);
  }, [toolExecutions, filter]);

  // Statistics
  const stats = useMemo(() => {
    return {
      total: toolExecutions.length,
      running: toolExecutions.filter((e) => e.status === 'running').length,
      complete: toolExecutions.filter((e) => e.status === 'complete').length,
      error: toolExecutions.filter((e) => e.status === 'error').length,
    };
  }, [toolExecutions]);

  const handleRetry = (execution: ToolExecution) => {
    if (onRetryTool) {
      onRetryTool(execution);
    }
  };

  const handleClearHistory = () => {
    if (onClearHistory) {
      onClearHistory();
    }
  };

  const formatTime = (date: Date) => {
    return new Intl.DateTimeFormat('en-US', {
      month: 'short',
      day: 'numeric',
      hour: '2-digit',
      minute: '2-digit',
      second: '2-digit',
    }).format(date);
  };

  const getToolIcon = (tool: string) => {
    switch (tool) {
      case 'web_search':
        return (
          <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M21 21l-6-6m2-5a7 7 0 11-14 0 7 7 0 0114 0z" />
          </svg>
        );
      case 'browser_open':
        return (
          <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M10 6H6a2 2 0 00-2 2v10a2 2 0 002 2h10a2 2 0 002-2v-4M14 4h6m0 0v6m0-6L10 14" />
          </svg>
        );
      case 'browser_click':
        return (
          <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M15 15l-2 5L9 9l11 4-5 2zm0 0l5 5M7.188 2.239l.777 2.897M5.136 7.965l-2.898-.777M13.95 4.05l-2.122 2.122m-5.657 5.656l-2.12 2.122" />
          </svg>
        );
      case 'os_command':
        return (
          <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M8 9l3 3-3 3m5 0h3M5 20h14a2 2 0 002-2V6a2 2 0 00-2-2H5a2 2 0 00-2 2v12a2 2 0 002 2z" />
          </svg>
        );
      case 'memory_recall':
      case 'memory_store':
        return (
          <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 5H7a2 2 0 00-2 2v12a2 2 0 002 2h10a2 2 0 002-2V7a2 2 0 00-2-2h-2M9 5a2 2 0 002 2h2a2 2 0 002-2M9 5a2 2 0 012-2h2a2 2 0 012 2" />
          </svg>
        );
      default:
        return (
          <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M10.325 4.317c.426-1.756 2.924-1.756 3.35 0a1.724 1.724 0 002.573 1.066c1.543-.94 3.31.826 2.37 2.37a1.724 1.724 0 001.065 2.572c1.756.426 1.756 2.924 0 3.35a1.724 1.724 0 00-1.066 2.573c.94 1.543-.826 3.31-2.37 2.37a1.724 1.724 0 00-2.572 1.065c-.426 1.756-2.924 1.756-3.35 0a1.724 1.724 0 00-2.573-1.066c-1.543.94-3.31-.826-2.37-2.37a1.724 1.724 0 00-1.065-2.572c-1.756-.426-1.756-2.924 0-3.35a1.724 1.724 0 001.066-2.573c-.94-1.543.826-3.31 2.37-2.37.996.608 2.296.07 2.572-1.065z" />
          </svg>
        );
    }
  };

  const getStatusColor = (status: ToolExecution['status']) => {
    switch (status) {
      case 'running':
        return 'text-yellow-400 bg-yellow-400/20 border-yellow-400/30';
      case 'complete':
        return 'text-green-400 bg-green-400/20 border-green-400/30';
      case 'error':
        return 'text-red-400 bg-red-400/20 border-red-400/30';
    }
  };

  return (
    <div className="flex flex-col h-full bg-slate-900 rounded-xl shadow-2xl overflow-hidden">
      {/* Header */}
      <div className="px-6 py-4 bg-gradient-to-r from-slate-800 to-slate-700 border-b border-slate-600">
        <div className="flex items-center justify-between mb-4">
          <div>
            <h2 className="text-white font-semibold flex items-center gap-2">
              <svg className="w-5 h-5 text-primary-500" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 3v2m6-2v2M9 19v2m6-2v2M5 9H3m2 6H3m18-6h-2m2 6h-2M7 19h10a2 2 0 002-2V7a2 2 0 00-2-2H7a2 2 0 00-2 2v10a2 2 0 002 2zM9 9h6v6H9V9z" />
              </svg>
              Tool Execution History
            </h2>
            <p className="text-xs text-slate-400 mt-1">
              Monitor all tool invocations and their results
            </p>
          </div>
          <button
            onClick={handleClearHistory}
            className="px-3 py-1 text-xs text-slate-400 hover:text-white hover:bg-slate-600 rounded-lg transition-colors"
            title="Clear history"
          >
            Clear
          </button>
        </div>

        {/* Statistics */}
        <div className="grid grid-cols-4 gap-3">
          <div className="px-3 py-2 bg-slate-700/50 rounded-lg">
            <div className="text-xs text-slate-400">Total</div>
            <div className="text-lg font-semibold text-white">{stats.total}</div>
          </div>
          <div className="px-3 py-2 bg-yellow-400/10 rounded-lg border border-yellow-400/20">
            <div className="text-xs text-yellow-400">Running</div>
            <div className="text-lg font-semibold text-yellow-400">{stats.running}</div>
          </div>
          <div className="px-3 py-2 bg-green-400/10 rounded-lg border border-green-400/20">
            <div className="text-xs text-green-400">Complete</div>
            <div className="text-lg font-semibold text-green-400">{stats.complete}</div>
          </div>
          <div className="px-3 py-2 bg-red-400/10 rounded-lg border border-red-400/20">
            <div className="text-xs text-red-400">Error</div>
            <div className="text-lg font-semibold text-red-400">{stats.error}</div>
          </div>
        </div>

        {/* Filters */}
        <div className="flex gap-2 mt-4">
          {(['all', 'running', 'complete', 'error'] as FilterType[]).map((filterType) => (
            <button
              key={filterType}
              onClick={() => setFilter(filterType)}
              className={`px-3 py-1 text-xs rounded-lg transition-colors ${
                filter === filterType
                  ? 'bg-primary-600 text-white'
                  : 'bg-slate-700 text-slate-400 hover:text-white'
              }`}
            >
              {filterType.charAt(0).toUpperCase() + filterType.slice(1)}
            </button>
          ))}
        </div>
      </div>

      {/* Execution list */}
      <div className="flex-1 overflow-y-auto px-6 py-4 space-y-3 scrollbar-thin scrollbar-thumb-slate-700 scrollbar-track-slate-800">
        <AnimatePresence>
          {filteredExecutions.length === 0 ? (
            <motion.div
              className="flex flex-col items-center justify-center h-full text-center"
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              exit={{ opacity: 0 }}
            >
              <div className="w-16 h-16 mb-4 rounded-full bg-slate-800 flex items-center justify-center">
                <svg className="w-8 h-8 text-slate-600" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 5H7a2 2 0 00-2 2v12a2 2 0 002 2h10a2 2 0 002-2V7a2 2 0 00-2-2h-2M9 5a2 2 0 002 2h2a2 2 0 002-2M9 5a2 2 0 012-2h2a2 2 0 012 2" />
                </svg>
              </div>
              <h3 className="text-lg font-semibold text-slate-300 mb-2">No executions found</h3>
              <p className="text-sm text-slate-500 max-w-sm">
                {filter !== 'all'
                  ? `No ${filter} tool executions to display`
                  : 'Tool executions will appear here when Aether performs actions'}
              </p>
            </motion.div>
          ) : (
            filteredExecutions.map((execution) => (
              <motion.div
                key={execution.id}
                className="bg-slate-800 rounded-lg border border-slate-700 overflow-hidden"
                initial={{ opacity: 0, y: 20 }}
                animate={{ opacity: 1, y: 0 }}
                exit={{ opacity: 0, y: -20 }}
                layout
              >
                {/* Execution header */}
                <button
                  onClick={() => setExpandedId(expandedId === execution.id ? null : execution.id)}
                  className="w-full px-4 py-3 flex items-center gap-3 hover:bg-slate-750 transition-colors"
                >
                  {/* Tool icon */}
                  <div className={`p-2 rounded-lg ${getStatusColor(execution.status)}`}>
                    {getToolIcon(execution.tool)}
                  </div>

                  {/* Tool info */}
                  <div className="flex-1 text-left">
                    <div className="flex items-center gap-2">
                      <span className="font-medium text-white">{execution.tool}</span>
                      <span className={`px-2 py-0.5 text-xs font-medium rounded-full border ${getStatusColor(execution.status)}`}>
                        {execution.status}
                      </span>
                    </div>
                    <div className="text-xs text-slate-400 mt-0.5">
                      {formatTime(execution.timestamp)}
                      {execution.duration && ` • ${execution.duration}ms`}
                    </div>
                  </div>

                  {/* Status indicator */}
                  {execution.status === 'running' && (
                    <motion.div
                      className="w-2 h-2 rounded-full bg-yellow-400"
                      animate={{ opacity: [1, 0.3, 1] }}
                      transition={{ duration: 1.5, repeat: Infinity }}
                    />
                  )}

                  {/* Expand indicator */}
                  <svg
                    className={`w-5 h-5 text-slate-400 transition-transform ${
                      expandedId === execution.id ? 'rotate-180' : ''
                    }`}
                    fill="none"
                    stroke="currentColor"
                    viewBox="0 0 24 24"
                  >
                    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M19 9l-7 7-7-7" />
                  </svg>
                </button>

                {/* Execution details (expanded) */}
                <AnimatePresence>
                  {expandedId === execution.id && (
                    <motion.div
                      className="px-4 pb-4 border-t border-slate-700"
                      initial={{ height: 0, opacity: 0 }}
                      animate={{ height: 'auto', opacity: 1 }}
                      exit={{ height: 0, opacity: 0 }}
                      transition={{ duration: 0.2 }}
                    >
                      {/* Parameters */}
                      {execution.parameters && (
                        <div className="mt-3">
                          <div className="text-xs font-medium text-slate-400 mb-2">Parameters</div>
                          <div className="p-3 bg-slate-900 rounded border border-slate-700">
                            <pre className="text-xs text-slate-300 overflow-x-auto">
                              {JSON.stringify(execution.parameters, null, 2)}
                            </pre>
                          </div>
                        </div>
                      )}

                      {/* Result */}
                      {execution.result && (
                        <div className="mt-3">
                          <div className="text-xs font-medium text-slate-400 mb-2">Result</div>
                          <div className="p-3 bg-slate-900 rounded border border-slate-700">
                            <p className="text-xs text-slate-300 whitespace-pre-wrap">
                              {execution.result}
                            </p>
                          </div>
                        </div>
                      )}

                      {/* Actions */}
                      <div className="flex gap-2 mt-3">
                        {execution.status === 'error' && (
                          <button
                            onClick={() => handleRetry(execution)}
                            className="px-3 py-1.5 text-xs bg-primary-600 hover:bg-primary-700 text-white rounded transition-colors flex items-center gap-1"
                          >
                            <svg className="w-3 h-3" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M4 4v5h.582m15.356 2A8.001 8.001 0 004.582 9m0 0H9m11 11v-5h-.581m0 0a8.003 8.003 0 01-15.357-2m15.357 2H15" />
                            </svg>
                            Retry
                          </button>
                        )}
                        <button
                          onClick={() => {
                            navigator.clipboard.writeText(
                              JSON.stringify(
                                {
                                  tool: execution.tool,
                                  status: execution.status,
                                  parameters: execution.parameters,
                                  result: execution.result,
                                  timestamp: execution.timestamp,
                                },
                                null,
                                2
                              )
                            );
                          }}
                          className="px-3 py-1.5 text-xs bg-slate-700 hover:bg-slate-600 text-slate-300 rounded transition-colors flex items-center gap-1"
                        >
                          <svg className="w-3 h-3" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M8 16H6a2 2 0 01-2-2V6a2 2 0 012-2h8a2 2 0 012 2v2m-6 12h8a2 2 0 002-2v-8a2 2 0 00-2-2h-8a2 2 0 00-2 2v8a2 2 0 002 2z" />
                          </svg>
                          Copy
                        </button>
                      </div>
                    </motion.div>
                  )}
                </AnimatePresence>
              </motion.div>
            ))
          )}
        </AnimatePresence>
      </div>
    </div>
  );
};
