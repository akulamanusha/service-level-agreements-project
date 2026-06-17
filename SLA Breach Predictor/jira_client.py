#!/usr/bin/env python3
"""
Jira Client Module for SLA Breach Predictor
Handles connection to Jira, fetching tickets, and updating tickets with risk scores.
"""

import os
import logging
from datetime import datetime
import pandas as pd
from jira import JIRA
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class JiraClient:
    """Client for interacting with Jira API."""
    
    def __init__(self):
        """Initialize Jira client with credentials from environment variables."""
        self.jira_url = os.getenv('JIRA_URL')
        self.jira_email = os.getenv('JIRA_EMAIL')
        self.jira_api_token = os.getenv('JIRA_API_TOKEN')
        
        if not all([self.jira_url, self.jira_email, self.jira_api_token]):
            logger.warning("Jira credentials not fully configured in environment variables")
        
        self.client = None
        self._connect()
    
    def _connect(self):
        """Establish connection to Jira."""
        try:
            if not all([self.jira_url, self.jira_email, self.jira_api_token]):
                logger.error("Missing required Jira credentials")
                return False
            
            self.client = JIRA(
                server=self.jira_url,
                basic_auth=(self.jira_email, self.jira_api_token)
            )
            logger.info(f"Successfully connected to Jira at {self.jira_url}")
            return True
        except Exception as e:
            logger.error(f"Failed to connect to Jira: {e}")
            return False
    
    def fetch_tickets(self, jql_query=None, project_key=None, max_results=100):
        """
        Fetch tickets from Jira based on JQL query or project key.
        
        Args:
            jql_query (str): Custom JQL query for filtering tickets
            project_key (str): Jira project key (e.g., 'PROJ')
            max_results (int): Maximum number of tickets to fetch
            
        Returns:
            pd.DataFrame: DataFrame containing ticket data with columns:
                         ticket_id, jira_key, subject, priority, created_at, updated_at,
                         sla_hours, status, assignee, description, comments
        """
        if not self.client:
            logger.error("Jira client not initialized")
            return pd.DataFrame()
        
        try:
            # Build JQL query
            if jql_query:
                query = jql_query
            elif project_key:
                query = f'project = "{project_key}" ORDER BY created DESC'
            else:
                query = 'ORDER BY created DESC'
            
            logger.info(f"Fetching tickets with JQL: {query}")
            
            # Fetch issues with all required fields
            issues = self.client.search_issues(
                jql_str=query,
                maxResults=max_results,
                fields=[
                    'key', 'summary', 'priority', 'created', 'updated', 'status',
                    'description', 'comment', 'issuetype', 'assignee'
                ]
            )
            
            logger.info(f"Successfully fetched {len(issues)} tickets from Jira")
            
            # Convert to DataFrame
            tickets_data = []
            for issue in issues:
                # Get comments
                comments = []
                if hasattr(issue.fields, 'comment') and issue.fields.comment:
                    for comment in issue.fields.comment.comments:
                        comments.append(comment.body)
                comments_text = ' | '.join(comments) if comments else issue.fields.description or 'No comments'
                
                # Map Jira fields to expected columns
                ticket_data = {
                    'ticket_id': issue.key,
                    'jira_key': issue.key,
                    'subject': issue.fields.summary or 'No subject',
                    'priority': self._get_priority_name(issue.fields.priority),
                    'created_at': issue.fields.created,
                    'updated_at': issue.fields.updated,
                    'sla_hours': self._get_default_sla_hours(issue.fields.priority),
                    'status': self._get_status_name(issue.fields.status),
                    'assignee': self._get_assignee_name(issue.fields.assignee),
                    'description': issue.fields.description or 'No description',
                    'comments': comments_text[:500] if comments_text else 'No comments'  # Limit length
                }
                tickets_data.append(ticket_data)
            
            df = pd.DataFrame(tickets_data)
            
            # Convert date columns to datetime
            if not df.empty:
                df['created_at'] = pd.to_datetime(df['created_at'])
                df['updated_at'] = pd.to_datetime(df['updated_at'])
            
            return df
            
        except Exception as e:
            logger.error(f"Error fetching tickets from Jira: {e}")
            raise
    
    def _get_priority_name(self, priority):
        """Extract priority name from Jira priority object."""
        if priority and hasattr(priority, 'name'):
            return priority.name
        return 'Medium'
    
    def _get_status_name(self, status):
        """Extract status name from Jira status object."""
        if status and hasattr(status, 'name'):
            return status.name
        return 'Unknown'
    
    def _get_assignee_name(self, assignee):
        """Extract assignee name from Jira assignee object."""
        if assignee and hasattr(assignee, 'displayName'):
            return assignee.displayName
        elif assignee and hasattr(assignee, 'name'):
            return assignee.name
        return 'Unassigned'
    
    def _get_default_sla_hours(self, priority):
        """
        Get default SLA hours based on priority.
        This can be customized based on your organization's SLA policies.
        """
        priority_name = self._get_priority_name(priority).lower()
        
        sla_mapping = {
            'critical': 4,
            'highest': 4,
            'high': 8,
            'medium': 24,
            'low': 48,
            'lowest': 72
        }
        
        return sla_mapping.get(priority_name, 24)
    
    def update_ticket_with_risk_score(self, jira_key, risk_score, reason):
        """
        Update a Jira ticket with risk score as a comment.
        
        Args:
            jira_key (str): Jira ticket key (e.g., 'PROJ-123')
            risk_score (int): Risk score (1-10)
            reason (str): Explanation for the risk score
        """
        if not self.client:
            logger.error("Jira client not initialized")
            return False
        
        try:
            comment = f"""
🚨 SLA Breach Risk Assessment

Risk Score: {risk_score}/10
Reason: {reason}

Generated by SLA Breach Predictor on {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}
            """.strip()
            
            self.client.add_comment(jira_key, comment)
            logger.info(f"Successfully updated ticket {jira_key} with risk score {risk_score}")
            return True
            
        except Exception as e:
            logger.error(f"Error updating ticket {jira_key}: {e}")
            return False
    
    def test_connection(self):
        """
        Test the Jira connection.
        
        Returns:
            bool: True if connection successful, False otherwise
        """
        if not self.client:
            return False
        
        try:
            # Try to fetch current user
            user = self.client.current_user()
            logger.info(f"Connection test successful. Connected as: {user.get('displayName', 'Unknown')}")
            return True
        except Exception as e:
            logger.error(f"Connection test failed: {e}")
            return False


def main():
    """Test function to verify Jira client functionality."""
    print("Testing Jira Client...")
    
    client = JiraClient()
    
    # Test connection
    if client.test_connection():
        print("✓ Connection successful")
    else:
        print("✗ Connection failed")
        return
    
    # Test fetching tickets
    print("\nFetching tickets...")
    df = client.fetch_tickets(max_results=5)
    
    if not df.empty:
        print(f"✓ Successfully fetched {len(df)} tickets")
        print("\nSample data:")
        print(df[['ticket_id', 'subject', 'priority', 'status']].head())
    else:
        print("✗ No tickets fetched")


if __name__ == "__main__":
    main()
