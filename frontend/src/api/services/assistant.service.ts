import apiClient from '../index';
import { ChatResponse } from '../interfaces';

export const aiAssistantService = {
  async chat(query: string): Promise<ChatResponse> {
    return (await apiClient.post("/assistant/chat", { query }, { timeout: 150000 })).data;
  },
};
